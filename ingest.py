from pathlib import Path

from langchain_chroma import Chroma
from langchain_community.document_loaders import Docx2txtLoader, PyPDFLoader
from langchain_core.documents import Document
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

DB_DIR = "chroma_db"
SUPPORTED = {".md", ".txt", ".pdf", ".docx"}

emb = HuggingFaceEmbeddings(model_name="BAAI/bge-small-en-v1.5")
_by_heading = MarkdownHeaderTextSplitter(headers_to_split_on=[("#", "h1"), ("##", "h2")])
_by_size = RecursiveCharacterTextSplitter(chunk_size=800, chunk_overlap=100)


def get_vectorstore():
    return Chroma(collection_name="policies", embedding_function=emb, persist_directory=DB_DIR)


def _load(path: Path) -> list[Document]:
    ext = path.suffix.lower()
    if ext == ".md":
        return _by_heading.split_text(path.read_text(encoding="utf-8"))
    if ext == ".txt":
        return [Document(page_content=path.read_text(encoding="utf-8"))]
    if ext == ".pdf":
        return PyPDFLoader(str(path)).load()          # one Document per page
    if ext == ".docx":
        return Docx2txtLoader(str(path)).load()
    raise ValueError(f"Unsupported file type: {ext}")


def index_file(path: Path, meta: dict) -> int:
    """Index one file and return the number of chunks.

    Re-indexing an existing doc_id replaces the old version. The new chunks are added
    first and the old ones removed afterwards, so a failure never leaves a policy missing.
    """
    chunks = [c for c in _by_size.split_documents(_load(path)) if c.page_content.strip()]
    if not chunks:
        raise ValueError("No readable text found. Scanned PDFs need OCR, which is not set up yet.")

    for c in chunks:
        # keep only the metadata we use; this also avoids None values that Chroma rejects
        keep = {k: v for k, v in c.metadata.items() if k in ("h1", "h2", "page") and v is not None}
        if "page" in keep:
            keep["page"] += 1                          # the PDF loader counts pages from 0
        c.metadata = {**keep, **meta}

    vs = get_vectorstore()
    old_ids = vs.get(where={"doc_id": meta["doc_id"]})["ids"]
    vs.add_documents(chunks)
    if old_ids:
        vs.delete(ids=old_ids)
    return len(chunks)