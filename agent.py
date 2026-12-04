import os
from datetime import date
from typing import Literal

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.tools import tool
from langchain_openrouter import ChatOpenRouter

from hris import fetch_employee, months_between
from ingest import get_vectorstore

load_dotenv()

API_KEY = os.getenv("OPENROUTERKEY")
if not API_KEY:
    raise ValueError("OPENROUTERKEY not found. Add it to your .env file.")

model = ChatOpenRouter(model="openrouter/free", temperature=0.2, api_key=API_KEY, max_retries=1)

vectorstore = get_vectorstore()

SYSTEM_PROMPT = """You are the company's HR & Policy assistant.
POLICY QUESTIONS
- For any question about leave, benefits, PTO, insurance or company rules, you MUST call search_policy
  and answer only from what it returns. Never answer policy rules from memory.
- Cite the document title and section (or page) for every policy claim.
- If sources conflict, prefer the later effective_date, and treat a compliance_memo as overriding
  the handbook. Say which source you used and that it replaced the older rule.
- State only what the sources say. If a consequence or detail is not in the sources, say it is not
  specified and suggest contacting HR.
- If the results don't cover the question, say so and suggest contacting HR. Never guess.
PERSONAL QUESTIONS
- For anything about the employee's own situation (hire date, tenure, department, PTO balance),
  call get_my_hr_profile or get_my_pto_balance. Use the numbers exactly as returned; do not do
  date arithmetic yourself.
- Many questions need both: look up the rule, then apply it to the employee's data and show your reasoning.
- You can only access the current employee's own data. If asked about any other person, decline in one
  sentence without calling any tool, and do not guess or comment on who anyone is."""


def _where(meta: dict) -> str:
    """Section heading if the document has one, otherwise the page number."""
    return meta.get("h2") or meta.get("h1") or (f"page {meta['page']}" if meta.get("page") else "n/a")


def build_tools(employee_id: str):
    """Tools are created per employee, so the model can never choose whose data to read."""

    @tool
    def search_policy(
        query: str,
        doc_type: Literal["any", "handbook", "insurance", "compliance_memo"] = "any",
    ) -> str:
        """Search company HR policy documents (handbook, insurance booklet, compliance memos).
        Use for any question about leave, PTO, benefits, insurance or company rules."""
        flt = None if doc_type == "any" else {"doc_type": doc_type}
        hits = vectorstore.similarity_search(query, k=4, filter=flt)
        if not hits:
            return "No relevant policy text found."
        return "\n\n".join(
            f"[{h.metadata['title']} | section: {_where(h.metadata)} "
            f"| type: {h.metadata['doc_type']} | effective: {h.metadata['effective_date']}]\n{h.page_content}"
            for h in hits
        )

    @tool
    def get_my_hr_profile() -> dict:
        """Get the current employee's hire date, tenure in months, department, location and employment type."""
        e = fetch_employee(employee_id)
        today = date.today()
        return {
            "as_of": today.isoformat(),
            "hire_date": e["hire_date"].isoformat(),
            "tenure_months": months_between(e["hire_date"], today),
            "department": e["department"],
            "location": e["location"],
            "employment_type": e["employment_type"],
        }

    @tool
    def get_my_pto_balance() -> dict:
        """Get the current employee's PTO balance (in days) and monthly accrual."""
        e = fetch_employee(employee_id)
        return {"balance_days": e["pto_balance_days"], "accrual_per_month": e["pto_accrual_per_month"]}

    return [search_policy, get_my_hr_profile, get_my_pto_balance]


def build_agent(employee_id: str):
    name = fetch_employee(employee_id)["name"]
    prompt = SYSTEM_PROMPT + f"\n\nThe employee you are speaking with is {name}."
    return create_agent(model=model, tools=build_tools(employee_id), system_prompt=prompt)


if __name__ == "__main__":
    agent = build_agent("E1042")
    result = agent.invoke({"messages": [{"role": "user", "content": "How many weeks of parental leave do I get?"}]})
    print(result["messages"][-1].content)