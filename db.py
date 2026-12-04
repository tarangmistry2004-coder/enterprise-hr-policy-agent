
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).parent / "chat.db"


@contextmanager
def _conn():
    """A fresh connection per call: safe with FastAPI's worker threads."""
    conn = sqlite3.connect(DB_PATH)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    with _conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                employee_id TEXT NOT NULL,
                role        TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content     TEXT NOT NULL,
                created_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )""")
        c.execute("CREATE INDEX IF NOT EXISTS idx_messages_emp ON messages (employee_id, id)")
        c.execute("""
            CREATE TABLE IF NOT EXISTS users (
            employee_id   TEXT PRIMARY KEY,
            password_hash TEXT NOT NULL
            )""")


def add_message(employee_id: str, role: str, content: str) -> int:
    with _conn() as c:
        cur = c.execute(
            "INSERT INTO messages (employee_id, role, content) VALUES (?, ?, ?)",
            (employee_id, role, content),
        )
        return cur.lastrowid


def get_recent(employee_id: str, limit: int = 20) -> list[dict]:
    """Last `limit` messages, oldest first, in the shape the agent expects."""
    with _conn() as c:
        rows = c.execute(
            "SELECT role, content FROM messages WHERE employee_id = ? ORDER BY id DESC LIMIT ?",
            (employee_id, limit),
        ).fetchall()
    return [{"role": role, "content": content} for role, content in reversed(rows)]


def delete_message(message_id: int) -> None:
    with _conn() as c:
        c.execute("DELETE FROM messages WHERE id = ?", (message_id,))

def set_password_hash(employee_id: str, password_hash: str) -> None:
    with _conn() as c:
        c.execute(
            "INSERT INTO users (employee_id, password_hash) VALUES (?, ?) "
            "ON CONFLICT(employee_id) DO UPDATE SET password_hash = excluded.password_hash",
            (employee_id, password_hash),
        )


def get_password_hash(employee_id: str) -> str | None:
    with _conn() as c:
        row = c.execute("SELECT password_hash FROM users WHERE employee_id = ?", (employee_id,)).fetchone()
    return row[0] if row else None