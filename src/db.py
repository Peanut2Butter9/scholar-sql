"""Database access: read-only connection for LLM-written SQL, and the schema text the LLM sees.

This is the last guardrail layer. Even if a write statement got past src/guardrails.py, this
connection cannot change anything: the file is opened read-only, an authorizer allows only reads,
and a progress handler stops slow queries.
"""
import re, sqlite3, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
BUILD_PATH = DATA / "scholar.db"     # dibuat ulang oleh ingest_openalex.py setiap build
# Database yang dipakai pipeline dan evaluasi: snapshot beku M0 (01_database.ipynb, bagian 8), supaya
# hasil gold tidak bergeser. sha256 0dc02fbbd2726543..., 6.828 paper, OpenAlex 27 Okt 2026.
DB_PATH = DATA / "scholar_2026-10-27.db"
SCHEMA_SQL = ROOT / "schema.sql"

MAX_ROWS = 200        # baris maksimum yang dikembalikan ke pipeline (dan LLM)
TIMEOUT_S = 5.0
BLOCKED_FUNCTIONS = {"load_extension", "readfile", "writefile", "edit", "fts3_tokenizer"}

_READ_ACTIONS = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION, sqlite3.SQLITE_RECURSIVE}


class QueryTimeout(RuntimeError):
    """Query dihentikan karena melewati TIMEOUT_S."""


def table_names(path=SCHEMA_SQL):
    return re.findall(r"^CREATE TABLE (\w+)", Path(path).read_text(), flags=re.M)


def schema_text(path=SCHEMA_SQL):
    """DDL with column comments, as given to the LLM (without the file header and indexes)."""
    text = Path(path).read_text().split("\n\n", 1)[1]
    return "\n".join(l for l in text.splitlines() if not l.startswith("CREATE INDEX")).strip()


def create(path=BUILD_PATH):
    """Writable connection to a new, empty database with the schema (used by the ingest and tests)."""
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA_SQL.read_text())
    return conn


def is_blocked_function(name):
    """Functions that reach files or extensions, and sqlite_* functions that reveal the engine (version, build options)."""
    name = name.lower()
    return name in BLOCKED_FUNCTIONS or name.startswith("sqlite_")


def _authorizer(action, arg1, arg2, db_name, trigger):
    if action not in _READ_ACTIONS:
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_READ and arg1 and arg1.startswith("sqlite_"):   # sqlite_master dan tabel internal lain
        return sqlite3.SQLITE_DENY
    if action == sqlite3.SQLITE_FUNCTION and arg2 and is_blocked_function(arg2):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def connect(path=DB_PATH):
    """Read-only connection for LLM-written SQL."""
    path = Path(path).resolve()
    if not path.exists():
        raise FileNotFoundError(f"{path} belum ada; jalankan src/ingest_openalex.py dulu")
    conn = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, check_same_thread=False)
    conn.execute("PRAGMA query_only = ON")   # harus sebelum authorizer, yang memblokir PRAGMA
    conn.set_authorizer(_authorizer)
    return conn


def run(conn, sql, max_rows=MAX_ROWS, timeout_s=TIMEOUT_S):
    """Run one query; return columns, at most max_rows rows, whether rows were cut off, and seconds."""
    t0 = time.perf_counter()
    deadline = t0 + timeout_s
    conn.set_progress_handler(lambda: time.perf_counter() > deadline, 10_000)
    try:
        cur = conn.execute(sql)
        rows = cur.fetchmany(max_rows + 1)
    except sqlite3.OperationalError as e:
        if "interrupted" in str(e):
            raise QueryTimeout(f"query took longer than {timeout_s:g} s") from e
        raise
    finally:
        conn.set_progress_handler(None, 0)
    return {"columns": [d[0] for d in cur.description], "rows": [list(r) for r in rows[:max_rows]],
            "truncated": len(rows) > max_rows, "seconds": round(time.perf_counter() - t0, 3)}
