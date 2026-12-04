import json
import re
import tempfile
from datetime import date
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from langchain_core.messages import AIMessageChunk
from pydantic import BaseModel

from agent import build_agent
from auth import (COOKIE_NAME, COOKIE_SECURE, DUMMY_PASSWORD, SESSION_HOURS,
                  make_token, read_token, verify_password)
from db import add_message, delete_message, get_password_hash, get_recent, init_db
from hris import fetch_employee
from ingest import SUPPORTED, get_vectorstore, index_file

app = FastAPI(title="Enterprise HR & Policy Agent")
init_db()

MAX_MSG = 20                      # messages of history the model sees
DOC_TYPES = {"handbook", "insurance", "compliance_memo"}
MAX_UPLOAD_MB = 15
agents: dict = {}                 # employee_id -> agent

TOOL_STATUS = {
    "search_policy": "Searching policy documents…",
    "get_my_hr_profile": "Checking your HR record…",
    "get_my_pto_balance": "Checking your PTO balance…",
}


# ---------- models ----------
class LoginIn(BaseModel):
    employee_id: str
    password: str


class chat_in(BaseModel):
    message: str


class chat_out(BaseModel):
    reply: str


# ---------- identity: always taken from the signed session cookie ----------
def current_emp(request: Request) -> str:
    token = request.cookies.get(COOKIE_NAME)
    emp_id = read_token(token) if token else None
    if not emp_id:
        raise HTTPException(401, "Not signed in")
    try:
        fetch_employee(emp_id)
    except KeyError:
        raise HTTPException(401, "Not signed in")
    return emp_id


def current_admin(emp_id: str = Depends(current_emp)) -> str:
    if fetch_employee(emp_id).get("role") != "hr_admin":
        raise HTTPException(403, "HR admin access required")
    return emp_id


# ---------- pages and sessions ----------
@app.get("/", include_in_schema=False)
def home():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.post("/login")
def login(body: LoginIn, response: Response):
    emp_id = body.employee_id.strip()
    stored = get_password_hash(emp_id)
    password_ok = verify_password(body.password, stored or DUMMY_PASSWORD) and stored is not None
    try:
        emp = fetch_employee(emp_id)
    except KeyError:
        emp = None
    if not password_ok or emp is None:
        raise HTTPException(401, "Invalid employee ID or password")
    response.set_cookie(COOKIE_NAME, make_token(emp_id), max_age=SESSION_HOURS * 3600,
                        httponly=True, samesite="lax", secure=COOKIE_SECURE)
    return {"employee_id": emp_id, "name": emp["name"], "role": emp.get("role", "employee")}


@app.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE_NAME)
    return {"ok": True}


@app.get("/me")
def me(emp_id: str = Depends(current_emp)):
    e = fetch_employee(emp_id)
    return {"employee_id": emp_id, "name": e["name"], "role": e.get("role", "employee")}


# ---------- chat ----------
def sse(payload: dict) -> str:
    return f"data: {json.dumps(payload)}\n\n"


def chunk_text(chunk) -> str:
    c = chunk.content
    if isinstance(c, str):
        return c
    if isinstance(c, list):          # some providers return a list of content blocks
        return "".join(b.get("text", "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    return ""


@app.post("/chat", response_model=chat_out)
def chat(body: chat_in, emp_id: str = Depends(current_emp)):
    if emp_id not in agents:
        agents[emp_id] = build_agent(emp_id)

    user_msg_id = add_message(emp_id, "user", body.message)
    try:
        result = agents[emp_id].invoke({"messages": get_recent(emp_id, MAX_MSG)})
    except Exception as exc:
        delete_message(user_msg_id)                    # don't keep an unanswered question
        raise HTTPException(502, f"Model error: {exc}")

    reply = chunk_text(result["messages"][-1]).strip()
    if not reply:
        delete_message(user_msg_id)
        raise HTTPException(502, "The model returned no answer. Try again.")
    add_message(emp_id, "assistant", reply)
    return chat_out(reply=reply)


@app.post("/chat/stream")
def chat_stream(body: chat_in, emp_id: str = Depends(current_emp)):
    if emp_id not in agents:
        agents[emp_id] = build_agent(emp_id)

    user_msg_id = add_message(emp_id, "user", body.message)
    history = get_recent(emp_id, MAX_MSG)              # includes the new question

    def event_stream():
        reply_parts, announced = [], set()
        try:
            for chunk, _meta in agents[emp_id].stream({"messages": history}, stream_mode="messages"):
                if not isinstance(chunk, AIMessageChunk):
                    continue                           # skip tool results
                for tc in chunk.tool_call_chunks or []:
                    name = tc.get("name")
                    if name and name not in announced:
                        announced.add(name)
                        yield sse({"type": "status", "text": TOOL_STATUS.get(name, "Working…")})
                text = chunk_text(chunk)
                if text:
                    reply_parts.append(text)
                    yield sse({"type": "token", "text": text})
        except Exception as exc:
            delete_message(user_msg_id)
            yield sse({"type": "error", "text": f"Model error: {exc}"})
            return

        reply = "".join(reply_parts).strip()
        if not reply:                                  # model returned nothing
            delete_message(user_msg_id)
            yield sse({"type": "error", "text": "The model returned no answer. Try again."})
            return
        add_message(emp_id, "assistant", reply)
        yield sse({"type": "done"})

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@app.get("/history")
def get_history(emp_id: str = Depends(current_emp)):
    return get_recent(emp_id, 50)


# ---------- HR admin: policy management ----------
@app.post("/admin/policies")
def upload_policy(
    file: UploadFile = File(...),
    title: str = Form(...),
    doc_type: str = Form(...),                         # handbook | insurance | compliance_memo
    effective_date: str = Form(...),                   # YYYY-MM-DD
    doc_id: str | None = Form(default=None),           # reuse an existing doc_id to replace that policy
    _admin: str = Depends(current_admin),
):
    filename = Path(file.filename or "").name
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED:
        raise HTTPException(400, f"Unsupported file type. Use one of: {', '.join(sorted(SUPPORTED))}")
    if not title.strip():
        raise HTTPException(400, "title is required")
    if doc_type not in DOC_TYPES:
        raise HTTPException(400, f"doc_type must be one of: {', '.join(sorted(DOC_TYPES))}")
    try:
        date.fromisoformat(effective_date)
    except ValueError:
        raise HTTPException(400, "effective_date must look like 2026-11-01")

    if doc_id:
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", doc_id):
            raise HTTPException(400, "doc_id may only contain letters, digits, dot, dash and underscore")
    else:
        doc_id = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:64] or "policy"

    data = file.file.read()
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"File is larger than {MAX_UPLOAD_MB} MB")

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"upload{ext}"              # fixed name: the uploaded filename never touches the disk
        path.write_bytes(data)
        try:
            chunks = index_file(path, {"doc_id": doc_id, "title": title.strip(), "doc_type": doc_type,
                                       "effective_date": effective_date, "filename": filename})
        except ValueError as exc:
            raise HTTPException(422, str(exc))
    return {"doc_id": doc_id, "title": title.strip(), "chunks": chunks}


@app.get("/admin/policies")
def list_policies(_admin: str = Depends(current_admin)):
    docs: dict = {}
    for m in get_vectorstore().get(include=["metadatas"])["metadatas"]:
        d = docs.setdefault(m["doc_id"], {"doc_id": m["doc_id"], "title": m["title"],
                                          "doc_type": m["doc_type"], "effective_date": m["effective_date"],
                                          "chunks": 0})
        d["chunks"] += 1
    return sorted(docs.values(), key=lambda d: d["title"])


@app.delete("/admin/policies/{doc_id}")
def delete_policy(doc_id: str, _admin: str = Depends(current_admin)):
    vs = get_vectorstore()
    ids = vs.get(where={"doc_id": doc_id})["ids"]
    if not ids:
        raise HTTPException(404, "No policy with that doc_id")
    vs.delete(ids=ids)
    return {"doc_id": doc_id, "chunks_removed": len(ids)}