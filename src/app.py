"""ScholarSQL API (M6): question → SQL → guardrails → read-only execution → grounded answer, or a refusal.

A glass-box demo: every response carries the generated SQL, the three guardrail layers' verdicts, the
result table, the answer with its grounding flags, and the full per-step trace (latency and tokens).

Run from the project root:
    .venv/bin/uvicorn app:app --app-dir src --port 8000
then open http://localhost:8000.

The live pipeline runs the chosen config (v3: dynamic few-shot). A visitor's question is not in the
embedding caches, so answering it needs bge-small at run time, which needs torch — install
requirements-app.txt, not the plain requirements.txt. The recorded demo (deploy/demo_recordings.json,
replayed by the static page) is built offline from the frozen eval runs and needs neither torch nor the API.

Settings (environment variables):
    GEMINI_API_KEY          required
    SCHOLARSQL_MODEL        Gemini model (default gemini-3.5-flash-lite)
    SCHOLARSQL_PROMPT       prompt version (default v3, the chosen config; see graph.PROMPT_FEATURES)
    RATE_LIMIT_PER_MINUTE   questions per minute per visitor (default 10)
    DAILY_QUESTION_LIMIT    questions per rolling 24 h for the whole server (default 150; protects the Gemini quota)
    RESULT_ROWS             result rows returned to the browser (default 50)
    ACCESS_CODE             if set, /api/ask requires this code in the X-Access-Code header (scripts/share_live.sh)
"""
import hmac
import json
import os
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

import db
import graph as pipeline
import llm

SRC = Path(__file__).resolve().parent
load_dotenv(SRC.parent / ".env")

MODEL = os.getenv("SCHOLARSQL_MODEL", llm.DEFAULT_MODEL)
PROMPT_VERSION = os.getenv("SCHOLARSQL_PROMPT", "v3")   # v3 = few-shot dinamis, konfigurasi terpilih (M3)
RATE_PER_MIN = int(os.getenv("RATE_LIMIT_PER_MINUTE", "10"))
DAILY_LIMIT = int(os.getenv("DAILY_QUESTION_LIMIT", "150"))
RESULT_ROWS = int(os.getenv("RESULT_ROWS", "50"))
ACCESS_CODE = os.getenv("ACCESS_CODE", "")   # kosong = tanpa kode akses
DEMO_PATH = SRC.parent / "deploy" / "demo_recordings.json"

state = {}
lock = threading.Lock()   # satu koneksi SQLite + satu graph dipakai satu pertanyaan sekaligus


class RateLimiter:
    """Batas per pengunjung per menit dan batas harian untuk seluruh server (jendela bergulir, di memori)."""

    def __init__(self, per_minute, per_day):
        self.per_minute, self.per_day = per_minute, per_day
        self.visitors = defaultdict(deque)
        self.all = deque()
        self._lock = threading.Lock()

    def check(self, key, now=None):
        """Catat satu pertanyaan; kembalikan pesan error kalau batas terlewati, None kalau boleh."""
        now = time.time() if now is None else now
        with self._lock:
            mine = self.visitors[key]
            while mine and now - mine[0] > 60:
                mine.popleft()
            while self.all and now - self.all[0] > 86400:
                self.all.popleft()
            if len(self.all) >= self.per_day:
                return "This demo has reached its daily question limit. Please try again tomorrow."
            if len(mine) >= self.per_minute:
                return f"Too many questions in a minute (limit {self.per_minute}). Please wait a moment."
            mine.append(now)
            self.all.append(now)
            return None


limiter = RateLimiter(RATE_PER_MIN, DAILY_LIMIT)


@asynccontextmanager
async def lifespan(app):
    if not os.getenv("GEMINI_API_KEY"):
        raise RuntimeError("GEMINI_API_KEY kosong; isi file .env atau secret server terlebih dahulu")
    state["conn"] = db.connect()
    state["graph"] = pipeline.build_graph(llm.gemini(MODEL), state["conn"], prompt_version=PROMPT_VERSION)
    yield
    state.clear()


app = FastAPI(title="ScholarSQL", version="0.1", lifespan=lifespan)


class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=400)


class StepOut(BaseModel):
    node: str
    seconds: float | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    intent: str | None = None       # generate: niat draf ini
    sql: str | None = None          # generate: SQL draf ini
    rows: int | None = None         # execute: jumlah baris
    error: str | None = None        # validate/execute: alasan ditolak
    grounded: bool | None = None    # answer
    unsupported: list[str] | None = None


class AskResponse(BaseModel):
    question: str
    status: str                     # answered | refused | clarify | failed
    intent: str                     # query | unanswerable | unsafe | ambiguous
    reason: str
    answerable: bool                # status == answered
    answer: str
    grounded: bool | None           # setiap angka jawaban didukung hasil (None kalau jawaban tak dibuat)
    unsupported: list[str]          # angka jawaban yang tidak ada di hasil/pertanyaan
    sql: str                        # SQL yang dijalankan (atau draf terakhir kalau tak ada yang jalan)
    attempts: int
    columns: list[str]
    rows: list[list]                # dibatasi RESULT_ROWS baris
    row_count: int
    truncated: bool
    guardrail: dict                 # {intent, ast_blocks: [str], read_only: true}
    steps: list[StepOut]
    timings_s: dict                 # {generate, validate, execute, answer, total}
    tokens: dict                    # {in, out}
    model: str


def client_key(request):
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() or (request.client.host if request.client else "unknown")


def to_response(s, question, model=MODEL, result_rows=RESULT_ROWS):
    """Turn the pipeline's final state into the glass-box response (shared by the live API and the recorded demo)."""
    steps = s.get("steps", [])
    rows = s.get("rows", []) or []
    timings = defaultdict(float)
    for x in steps:
        if x.get("seconds"):
            timings[x["node"]] += x["seconds"]
    ast_blocks = [x["error"] for x in steps if x["node"] == "validate" and x.get("error")]
    return AskResponse(
        question=question, status=s["status"], intent=s.get("intent", ""), reason=s.get("reason", ""),
        answerable=s["status"] == "answered", answer=s.get("answer", ""),
        grounded=s.get("grounded"), unsupported=s.get("unsupported", []) or [],
        sql=s.get("sql") or s.get("draft_sql", ""), attempts=s.get("attempts", 0),
        columns=s.get("columns", []) or [], rows=[r[:] for r in rows[:result_rows]], row_count=len(rows),
        truncated=bool(s.get("truncated")) or len(rows) > result_rows,
        guardrail={"intent": s.get("intent", ""), "ast_blocks": ast_blocks, "read_only": True},
        steps=[StepOut(**x) for x in steps],
        timings_s={**{k: round(v, 2) for k, v in timings.items()}, "total": round(sum(timings.values()), 2)},
        tokens={"in": sum(x.get("tokens_in", 0) for x in steps), "out": sum(x.get("tokens_out", 0) for x in steps)},
        model=model)


@app.get("/api/health")
def health():
    return {"status": "ok" if state else "starting", "model": MODEL, "prompt_version": PROMPT_VERSION,
            "rate_limit_per_minute": RATE_PER_MIN, "daily_question_limit": DAILY_LIMIT,
            "result_rows": RESULT_ROWS, "access_code_required": bool(ACCESS_CODE)}


@app.get("/api/demo")
def demo():
    """The recorded examples (deploy/demo_recordings.json), so the UI can show real runs without the API."""
    if not DEMO_PATH.exists():
        raise HTTPException(404, "No recorded demo yet; build it with scripts/build_demo.py.")
    return JSONResponse(json.loads(DEMO_PATH.read_text()))


@app.post("/api/ask", response_model=AskResponse)
def ask(req: AskRequest, request: Request):
    msg = limiter.check(client_key(request))
    if msg:
        raise HTTPException(429, msg)
    if ACCESS_CODE and not hmac.compare_digest(request.headers.get("x-access-code", ""), ACCESS_CODE):
        raise HTTPException(401, "This demo needs the access code that came with the link.")
    question = req.question.strip()
    try:
        with lock:   # koneksi SQLite & graph dipakai serial; satu pertanyaan sekaligus
            s = pipeline.ask(state["graph"], question)
    except llm.DailyQuotaExceeded:
        raise HTTPException(503, "The Gemini free-tier quota for today is used up. Try again after it resets.")
    except Exception as e:
        raise HTTPException(502, f"The pipeline failed: {str(e)[:200]}")
    return to_response(s, question)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(SRC / "static" / "index.html")
