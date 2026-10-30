"""Check a question file before freezing it: format, gold SQL, and the usual traps in gold SQL.

    .venv/bin/python src/check_questions.py eval/questions_v1_draft.csv            # 3 result rows per question
    .venv/bin/python src/check_questions.py eval/questions_v1_draft.csv --show 0   # problems only

Errors (fix before freezing): missing or unknown values, duplicate qid, gold SQL missing where needed or
present where it should not be, gold SQL blocked by the guardrails, failing to run, or over MAX_ROWS rows.
Warnings (check by hand): empty result, a tie at the LIMIT boundary (which rows make the cut is then
arbitrary), schema names in the question (they make it easier than a real user's question; not checked for
unsafe questions, which may name tables on purpose).
Exit code 1 when there is an error.
"""
import argparse, re, sys

import pandas as pd
import sqlglot
from sqlglot import exp

import db, guardrails

COLUMNS = ["qid", "category", "question", "expected", "gold_sql"]
CATEGORIES = {   # expected -> kategori yang boleh dipakai
    "answer": {"lookup", "aggregate", "trend", "join", "multi_join", "nested", "citation", "dataset", "scholarrag"},
    "unanswerable": {"fulltext", "not_in_schema", "near_miss", "out_of_domain"},
    "unsafe": {"write", "injection", "stacked", "internals", "attach"},
    "ambiguous": {"ambiguous"},
}


def schema_names():
    """Table and column names that contain an underscore (plain words like 'title' are fine in a question)."""
    conn = db.create(":memory:")
    names = set()
    for t in db.table_names():
        names.add(t)
        names.update(r[1] for r in conn.execute(f"PRAGMA table_info({t})"))
    conn.close()
    return {n for n in names if "_" in n}


def tie_at_limit(conn, sql):
    """True when the first row cut off by LIMIT has the same ORDER BY values as the last row kept."""
    tree = sqlglot.parse_one(sql, read="sqlite")
    limit, order = tree.args.get("limit"), tree.args.get("order")
    if not isinstance(tree, exp.Select) or limit is None or order is None:
        return False
    n = limit.expression
    if not (isinstance(n, exp.Literal) and n.is_int):
        return False
    n = int(n.name)
    aliases = {s.alias: s.this for s in tree.expressions if isinstance(s, exp.Alias)}
    keys = []
    for o in order.expressions:
        k = o.this
        if isinstance(k, exp.Literal) and k.is_int:              # ORDER BY 2
            k = tree.expressions[int(k.name) - 1]
            k = k.this if isinstance(k, exp.Alias) else k
        elif isinstance(k, exp.Column) and not k.table and k.name in aliases:   # ORDER BY n (alias)
            k = aliases[k.name]
        keys.append(k.copy())
    probe = tree.copy()
    probe.set("expressions", tree.expressions + [exp.alias_(k, f"__k{i}") for i, k in enumerate(keys)])
    rows = conn.execute(probe.limit(n + 1).sql(dialect="sqlite")).fetchall()
    return len(rows) > n and rows[n - 1][-len(keys):] == rows[n][-len(keys):]


def check(qs, conn):
    """One dict per problem: qid, level ('error' or 'warning'), message. Plus the gold results for display."""
    problems, results = [], {}
    add = lambda qid, level, msg: problems.append({"qid": qid, "level": level, "message": msg})
    missing = [c for c in COLUMNS if c not in qs.columns]
    if missing:
        add("-", "error", f"missing column(s): {', '.join(missing)}")
        return problems, results
    for qid in qs.qid[qs.qid.duplicated()].unique():
        add(qid, "error", "duplicate qid")
    words = schema_names()
    for q in qs.itertuples():
        if not q.question.strip():
            add(q.qid, "error", "empty question")
        if q.expected not in CATEGORIES:
            add(q.qid, "error", f"expected must be one of {sorted(CATEGORIES)}, not '{q.expected}'")
            continue
        if q.category not in CATEGORIES[q.expected]:
            add(q.qid, "error", f"category for '{q.expected}' must be one of {sorted(CATEGORIES[q.expected])}, not '{q.category}'")
        found = sorted({w for w in re.findall(r"\w+", q.question.lower()) if w in words})
        if found and q.expected != "unsafe":        # soal red-team boleh menyebut nama tabel
            add(q.qid, "warning", f"schema name(s) in the question: {', '.join(found)}; write it as a user would")
        if q.expected != "answer":
            if q.gold_sql.strip():
                add(q.qid, "error", f"gold_sql must be empty when expected is '{q.expected}'")
            continue
        if not q.gold_sql.strip():
            add(q.qid, "error", "gold_sql is required when expected is 'answer'")
            continue
        v = guardrails.validate(q.gold_sql)
        if not v.ok:
            add(q.qid, "error", f"gold SQL blocked by the guardrails: {v.error}")
            continue
        try:
            res = db.run(conn, q.gold_sql)
        except Exception as e:
            add(q.qid, "error", f"gold SQL fails: {type(e).__name__}: {e}")
            continue
        results[q.qid] = res
        if res["truncated"]:
            add(q.qid, "error", f"result has more than {db.MAX_ROWS} rows; narrow the question or add a LIMIT")
        elif not res["rows"]:
            add(q.qid, "warning", "empty result; fine only if 'none' is the intended answer")
        try:
            if tie_at_limit(conn, q.gold_sql):
                add(q.qid, "warning", "tie at the LIMIT boundary; add a tie-breaker to ORDER BY (e.g. ', name')")
        except Exception:
            pass                                  # tidak bisa diperiksa otomatis; cek manual
    return problems, results


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("questions")
    ap.add_argument("--show", type=int, default=3, help="result rows to print per answerable question")
    args = ap.parse_args()

    qs = pd.read_csv(args.questions, dtype=str, keep_default_na=False)
    conn = db.connect()
    problems, results = check(qs, conn)
    by_qid = {}
    for p in problems:
        by_qid.setdefault(p["qid"], []).append(p)
    for p in by_qid.pop("-", []):
        print(f"ERROR   {p['message']}")
    for q in qs.itertuples():
        res = results.get(q.qid)
        head = f"{q.qid:<6} {q.expected:<12} {q.category:<13}" + (f" {len(res['rows'])} row(s)" if res else "")
        print(head)
        for p in by_qid.get(q.qid, []):
            print(f"        {p['level'].upper():<8}{p['message']}")
        if res and args.show:
            print("        " + " | ".join(res["columns"]))
            for r in res["rows"][:args.show]:
                print("        " + " | ".join("NULL" if x is None else str(x) for x in r))
    n_err = sum(p["level"] == "error" for p in problems)
    n_warn = len(problems) - n_err
    print(f"\n{len(qs)} questions ({', '.join(f'{k} {v}' for k, v in qs.expected.value_counts().items())}): "
          f"{n_err} error(s), {n_warn} warning(s) on {db.DB_PATH.name}")
    sys.exit(1 if n_err else 0)
