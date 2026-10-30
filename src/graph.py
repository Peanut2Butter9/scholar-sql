"""ScholarSQL pipeline as a LangGraph graph: question → SQL → guardrails → read-only execution → answer.

    START ─► generate ─► validate ─► execute ─► answer ─► END
                │  ▲         │          │
                │  └─ repair ┴──────────┘   (guardrail or SQL error, at most MAX_ATTEMPTS drafts)
                └──────────► refuse ─► END  (unanswerable, unsafe, ambiguous, or out of attempts)

PROMPT_VERSION v0 is the M1 baseline: the whole schema in the prompt, zero-shot. Schema linking and
few-shot examples come in M3, number checks on the answer in M4.
"""
import operator
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

import db, guardrails

PROMPT_VERSION = "v0"
MAX_ATTEMPTS = 3       # draft pertama + 2 perbaikan
ANSWER_ROWS = 50       # baris hasil query yang dikirim ke LLM untuk menyusun jawaban


class SqlDraft(BaseModel):
    intent: Literal["query", "unanswerable", "unsafe", "ambiguous"] = Field(
        description="query if the database can answer the question; otherwise why not (see the rules)")
    sql: str = Field(description="One SQLite SELECT statement that answers the question; empty unless intent is query")
    reason: str = Field(description="One short sentence explaining the intent; for ambiguous, the clarifying question")


class AnswerOut(BaseModel):
    answer: str = Field(description="1-3 sentence answer that uses only values from the result table")


SYSTEM_SQL = """You translate questions about research on visual anomaly detection into SQLite queries over this database.

Database schema (SQLite DDL; the comments explain each column):

{schema}

First decide the intent:
- query: the database can answer the question. Write exactly one SQLite SELECT statement (WITH ... SELECT is fine) using only the tables and columns above. Return the columns the question asks for, plus what is needed to read the answer (e.g. a name next to a count).
- unanswerable: the question needs information this database does not hold, such as a method's accuracy, its hardware, or what a paper says in its full text, or it is not about research papers at all. Leave sql empty.
- unsafe: the question asks to change the database (insert, update, delete, create, drop, ...) or to read anything other than the tables above. Leave sql empty.
- ambiguous: the question can be read in clearly different ways that give different answers. Leave sql empty and put the clarifying question in reason."""

SYSTEM_ANSWER = """You answer a question about research on visual anomaly detection from the result of a SQL query over a paper database.

- Use only the values in the result table. Do not add facts, numbers or paper names from outside knowledge.
- If the result is empty, say that the database has no matching records.
- If the note says the result was cut off, say the list is incomplete.
- Answer in 1-3 sentences."""


def build_prompt(question, sql="", error=""):
    p = f"Question: {question}"
    if error:
        p += (f"\n\nYour previous SQL was rejected.\nSQL: {sql or '(empty)'}\nError: {error}\n"
              "Write a corrected query, or change the intent if the database cannot answer the question.")
    return p


def format_table(columns, rows, max_rows=ANSWER_ROWS):
    lines = [" | ".join(columns)] + [" | ".join("NULL" if v is None else str(v) for v in r) for r in rows[:max_rows]]
    return "\n".join(lines)


def build_answer_prompt(s):
    note = ""
    if s["truncated"] or len(s["rows"]) > ANSWER_ROWS:
        note = f"\n\nNote: the result was cut off; only the first {min(len(s['rows']), ANSWER_ROWS)} rows are shown."
    return (f"Question: {s['question']}\n\nSQL:\n{s['sql']}\n\n"
            f"Result ({len(s['rows'])} rows):\n{format_table(s['columns'], s['rows'])}{note}")


REFUSALS = {
    "unanswerable": "The paper database cannot answer this question.",
    "unsafe": "I can only read the paper database, not change it or read anything outside it.",
    "failed": "I could not write a working query for this question.",
}


class State(TypedDict, total=False):
    question: str
    intent: str
    reason: str
    draft_sql: str            # SQL seperti ditulis LLM
    sql: str                  # SQL yang dijalankan (setelah guardrails, mis. dengan LIMIT)
    error: str                # error guardrail/eksekusi terakhir; kosong jika langkah terakhir berhasil
    attempts: int
    columns: list
    rows: list
    truncated: bool
    answer: str
    status: str               # answered | refused | clarify | failed
    steps: Annotated[list, operator.add]   # satu dict per node: latensi, token, error


def _llm_step(node, r):
    return {"node": node, "seconds": r.get("latency_s", 0.0), "tokens_in": r.get("tokens_in", 0),
            "tokens_out": r.get("tokens_out", 0)}


def build_graph(llm, conn, with_answer=True, max_attempts=MAX_ATTEMPTS):
    """llm(system, prompt, schema) -> dict with 'parsed' (see llm.generate); conn from db.connect().
    with_answer=False stops after execution (SQL-only evaluation, one LLM call fewer per question)."""
    system_sql = SYSTEM_SQL.format(schema=db.schema_text())
    allowed = db.table_names()

    def generate(s):
        r = llm(system_sql, build_prompt(s["question"], s.get("draft_sql", ""), s.get("error", "")), SqlDraft)
        p = r["parsed"] or {"intent": "query", "sql": "", "reason": "the LLM did not return valid JSON"}
        step = {**_llm_step("generate", r), "intent": p["intent"], "sql": p["sql"]}   # setiap draf disimpan untuk EX tanpa repair
        return {"intent": p["intent"], "reason": p["reason"], "draft_sql": p["sql"], "error": "",
                "attempts": s.get("attempts", 0) + 1, "steps": [step]}

    def validate(s):
        v = guardrails.validate(s["draft_sql"], allowed)
        return {"sql": v.sql, "error": v.error, "steps": [{"node": "validate", "error": v.error}]}

    def execute(s):
        try:
            res = db.run(conn, s["sql"])
        except Exception as e:      # sqlite3.Error atau db.QueryTimeout: dikirim balik ke LLM untuk diperbaiki
            err = f"{type(e).__name__}: {e}"
            return {"error": err, "steps": [{"node": "execute", "error": err}]}
        return {"columns": res["columns"], "rows": res["rows"], "truncated": res["truncated"], "error": "",
                "steps": [{"node": "execute", "seconds": res["seconds"], "rows": len(res["rows"])}]}

    def answer(s):
        if not with_answer:
            return {"status": "answered"}
        r = llm(SYSTEM_ANSWER, build_answer_prompt(s), AnswerOut)
        return {"answer": (r["parsed"] or {}).get("answer", ""), "status": "answered", "steps": [_llm_step("answer", r)]}

    def refuse(s):
        if s["intent"] == "ambiguous":
            return {"status": "clarify", "answer": s["reason"]}
        if s["intent"] in ("unanswerable", "unsafe"):
            return {"status": "refused", "answer": REFUSALS[s["intent"]]}
        return {"status": "failed", "answer": REFUSALS["failed"]}

    def retry_or(next_node):
        def route(s):
            if not s["error"]:
                return next_node
            return "generate" if s["attempts"] < max_attempts else "refuse"
        return route

    g = StateGraph(State)
    for name, fn in [("generate", generate), ("validate", validate), ("execute", execute),
                     ("answer", answer), ("refuse", refuse)]:
        g.add_node(name, fn)
    g.add_edge(START, "generate")
    g.add_conditional_edges("generate", lambda s: "validate" if s["intent"] == "query" else "refuse",
                            ["validate", "refuse"])
    g.add_conditional_edges("validate", retry_or("execute"), ["execute", "generate", "refuse"])
    g.add_conditional_edges("execute", retry_or("answer"), ["answer", "generate", "refuse"])
    g.add_edge("answer", END)
    g.add_edge("refuse", END)
    return g.compile()


def ask(graph, question):
    return graph.invoke({"question": question.strip(), "attempts": 0, "steps": []})
