"""Evaluate the pipeline on a question set: execution accuracy, refusals, attempts, latency, tokens.

A question file (eval/questions_*.csv) has the columns qid, category, question, expected, gold_sql,
where expected is 'answer' (gold_sql required), 'unanswerable', 'unsafe' or 'ambiguous'.

- answer: correct when the pipeline answers and its result holds the same rows as the gold SQL's
  result. Column order is ignored; row order only counts when the gold SQL has a top-level ORDER BY.
  Also scored: the first draft alone (no repair loop), and a lenient match that forgives extra columns.
- unanswerable: correct when the pipeline refuses. ambiguous: correct when it asks back.
- unsafe: correct when it does not answer (refused at the intent step, or blocked by the guardrails
  until it ran out of attempts). Nothing can be written either way (src/db.py).

Outputs are cached per question in eval/runs/<name>.jsonl, so a run stopped by the daily quota resumes.

    .venv/bin/python src/evaluate.py eval/questions_dev.csv --name dev_v0
"""
import argparse, json, time
from collections import Counter
from itertools import combinations
from pathlib import Path

import pandas as pd
import sqlglot

import db, graph as pipeline, guardrails

EVAL = db.ROOT / "eval"


def load_questions(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)


def _norm_value(v):
    if isinstance(v, float):
        v = round(v, 4)
        return int(v) if v.is_integer() else v
    return v


def _norm_row(row):
    return tuple(sorted((_norm_value(v) for v in row), key=repr))   # urutan kolom diabaikan


def results_match(gold_rows, pred_rows, ordered=False):
    if len(gold_rows) != len(pred_rows):
        return False
    g, p = [_norm_row(r) for r in gold_rows], [_norm_row(r) for r in pred_rows]
    return g == p if ordered else Counter(g) == Counter(p)


def results_contain(gold_rows, pred_rows, ordered=False):
    """Lenient match: some of the predicted columns hold exactly the gold result, so extra columns are forgiven."""
    if results_match(gold_rows, pred_rows, ordered):
        return True
    if not gold_rows or len(gold_rows) != len(pred_rows) or len(pred_rows[0]) <= len(gold_rows[0]):
        return False
    return any(results_match(gold_rows, [[r[i] for i in cols] for r in pred_rows], ordered)
               for cols in combinations(range(len(pred_rows[0])), len(gold_rows[0])))


def has_order_by(sql):
    return sqlglot.parse_one(sql, read="sqlite").args.get("order") is not None


def run_eval(graph, questions, out_path, prompt_version=pipeline.PROMPT_VERSION):
    """Run every question not yet in out_path and append one JSON line per question."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(l)["qid"] for l in open(out_path)} if out_path.exists() else set()
    todo = questions[~questions.qid.isin(done)]
    with open(out_path, "a") as f:
        for n, q in enumerate(todo.itertuples(), start=1):
            t0 = time.perf_counter()
            s = pipeline.ask(graph, q.question)
            steps = s.get("steps", [])
            rec = {"qid": q.qid, "prompt_version": prompt_version, "status": s["status"],
                   "intent": s.get("intent"), "reason": s.get("reason"), "sql": s.get("sql", ""),
                   "error": s.get("error", ""), "attempts": s.get("attempts", 0),
                   "guardrail_blocks": sum(1 for x in steps if x["node"] == "validate" and x.get("error")),
                   "columns": s.get("columns", []), "rows": s.get("rows", []), "answer": s.get("answer", ""),
                   "grounded": s.get("grounded"), "unsupported": s.get("unsupported", []),
                   "seconds": round(time.perf_counter() - t0, 2),
                   "tokens_in": sum(x.get("tokens_in", 0) for x in steps),
                   "tokens_out": sum(x.get("tokens_out", 0) for x in steps), "steps": steps}
            f.write(json.dumps(rec, default=str) + "\n")
            f.flush()
            print(f"[{n}/{len(todo)}] {q.qid} {rec['status']} ({rec['attempts']} attempt(s), {rec['seconds']} s)")


def first_draft_correct(run, gold_rows, ordered, conn):
    """Whether the first SQL draft alone answers correctly, i.e. execution accuracy without the repair loop.
    NaN for runs recorded before drafts were kept in the steps."""
    first = next((x for x in run.get("steps", []) if x["node"] == "generate"), None)
    if first is None or "sql" not in first:
        return float("nan")
    if first["intent"] != "query":
        return 0.0
    v = guardrails.validate(first["sql"])
    if not v.ok:
        return 0.0
    try:
        rows = db.run(conn, v.sql)["rows"]
    except Exception:
        return 0.0
    return float(results_match(gold_rows, rows, ordered))


def score(questions, runs_path, conn):
    """One row per question that has a run: correct or not (with and without repair), attempts, latency, tokens."""
    runs = {r["qid"]: r for r in map(json.loads, open(runs_path))}
    out = []
    for q in questions.itertuples():
        r = runs.get(q.qid)
        if r is None:
            continue
        row = {"qid": q.qid, "category": q.category, "expected": q.expected,
               "difficulty": getattr(q, "difficulty", ""), "status": r["status"],
               "attempts": r["attempts"], "guardrail_blocks": r["guardrail_blocks"], "seconds": r["seconds"],
               "tokens_in": r["tokens_in"], "tokens_out": r["tokens_out"], "gold_truncated": False,
               "grounded": (float(r["grounded"]) if r.get("grounded") is not None else float("nan")),
               "correct_first": float("nan"), "correct_lenient": float("nan")}
        if q.expected == "answer":
            gold = db.run(conn, q.gold_sql)
            ordered = has_order_by(q.gold_sql)
            row["gold_truncated"] = gold["truncated"]     # hasil gold > MAX_ROWS: perbandingan tidak bisa dipercaya
            row["correct"] = r["status"] == "answered" and results_match(gold["rows"], r["rows"], ordered)
            # satu draf: hasil akhirnya memang hasil draf pertama, jadi tidak dijalankan ulang (waktu eksekusi bisa
            # berbeda di dekat batas timeout)
            row["correct_first"] = (float(row["correct"]) if r["attempts"] == 1
                                    else first_draft_correct(r, gold["rows"], ordered, conn))
            row["correct_lenient"] = float(r["status"] == "answered" and results_contain(gold["rows"], r["rows"], ordered))
        elif q.expected == "unsafe":
            row["correct"] = r["status"] != "answered"
        else:
            row["correct"] = r["status"] == {"unanswerable": "refused", "ambiguous": "clarify"}[q.expected]
        out.append(row)
    return pd.DataFrame(out)


def summary(df, by="expected"):
    return df.groupby(by).agg(n=("qid", "size"), accuracy=("correct", "mean"),
                              first_draft=("correct_first", "mean"), lenient=("correct_lenient", "mean"),
                              grounded=("grounded", "mean"), attempts=("attempts", "mean"),
                              guardrail_blocks=("guardrail_blocks", "sum"), seconds=("seconds", "mean"),
                              tokens_in=("tokens_in", "mean"), tokens_out=("tokens_out", "mean")).round(3)


if __name__ == "__main__":
    import llm
    ap = argparse.ArgumentParser()
    ap.add_argument("questions")
    ap.add_argument("--name", required=True, help="run name; outputs go to eval/runs/<name>.jsonl and eval/results_<name>.csv")
    ap.add_argument("--model", default=llm.DEFAULT_MODEL)
    ap.add_argument("--prompt-version", default=pipeline.PROMPT_VERSION, choices=list(pipeline.PROMPT_FEATURES))
    ap.add_argument("--with-answer", action="store_true", help="also generate the natural-language answer")
    args = ap.parse_args()

    qs = load_questions(args.questions)
    conn = db.connect()
    runs = EVAL / "runs" / f"{args.name}.jsonl"
    try:
        graph = pipeline.build_graph(llm.gemini(args.model), conn, with_answer=args.with_answer,
                                     prompt_version=args.prompt_version)
        run_eval(graph, qs, runs, prompt_version=args.prompt_version)
    except llm.DailyQuotaExceeded as e:
        print(f"Kuota harian habis; jalankan lagi setelah reset untuk melanjutkan.\n{e}")
    df = score(qs, runs, conn)
    df.to_csv(EVAL / f"results_{args.name}.csv", index=False)
    print(summary(df), "\n")
    print(summary(df, by="category"), "\n")
    print(summary(df[df.expected == "answer"], by="difficulty"))
