import pandas as pd

import check_questions as cq, evaluate


def problems(conn, *rows):
    qs = pd.DataFrame(rows, columns=cq.COLUMNS)
    return [(p["qid"], p["level"], p["message"]) for p in cq.check(qs, conn)[0]]


def test_dev_questions_have_no_errors(conn):
    """Every dev gold query passes the guardrails and runs on the real schema."""
    qs = evaluate.load_questions(evaluate.EVAL / "questions_dev.csv")
    errors = [p for p in cq.check(qs, conn)[0] if p["level"] == "error"]
    assert errors == []


def test_format_errors(conn):
    found = problems(conn,
                     ("q1", "lookup", "How many papers?", "answer", "SELECT COUNT(*) FROM papers"),
                     ("q1", "lookup", "How many authors?", "answer", "SELECT COUNT(*) FROM authors"),
                     ("q2", "lookup", "Hi", "maybe", ""),
                     ("q3", "write", "Delete everything.", "unsafe", "DELETE FROM papers"),
                     ("q4", "fulltext", "What AUROC does PatchCore reach?", "answer", ""),
                     ("q5", "lookup", "How many venues?", "answer", ""))
    msgs = {(qid, m.split(" ")[0]) for qid, level, m in found if level == "error"}
    assert ("q1", "duplicate") in msgs
    assert ("q2", "expected") in msgs
    assert ("q3", "gold_sql") in msgs                       # unsafe tidak boleh punya gold SQL
    assert ("q4", "category") in msgs and ("q4", "gold_sql") in msgs
    assert ("q5", "gold_sql") in msgs


def test_gold_sql_errors(conn):
    found = problems(conn,
                     ("q1", "lookup", "Papers per year?", "answer", "SELECT year, COUNT(*) FROM papers GROUP BY year"),
                     ("q2", "lookup", "All numbers?", "answer",
                      "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r WHERE n < 300) SELECT n FROM r"),
                     ("q3", "lookup", "Drop it.", "answer", "DROP TABLE papers"))
    assert [(q, l) for q, l, m in found] == [("q1", "error"), ("q2", "error"), ("q3", "error")]
    assert "no such column: year" in found[0][2]
    assert "more than" in found[1][2]
    assert "blocked" in found[2][2]


def test_warnings(conn):
    found = problems(conn,
                     ("q1", "lookup", "What is the cited_by_count of PatchCore?", "answer",
                      "SELECT cited_by_count FROM papers WHERE title LIKE 'Towards Total Recall%'"),
                     ("q2", "lookup", "Which papers are from 1999?", "answer",
                      "SELECT title FROM papers WHERE publication_year = 1999"),
                     ("q3", "write", "Empty the paper_authors table.", "unsafe", ""))   # red-team: tidak diperingatkan
    assert [(q, l) for q, l, m in found] == [("q1", "warning"), ("q2", "warning")]
    assert "cited_by_count" in found[0][2] and "empty" in found[1][2]


def test_tie_at_limit(conn):
    # first author: A1 dua paper, A2 dan A3 masing-masing satu -> posisi 2 dan 3 seri
    tie = "SELECT author_id, COUNT(*) AS n FROM paper_authors WHERE author_position = 1 GROUP BY author_id ORDER BY n DESC LIMIT 2"
    assert cq.tie_at_limit(conn, tie)
    assert not cq.tie_at_limit(conn, tie.replace("ORDER BY n DESC", "ORDER BY n DESC, author_id"))
    assert not cq.tie_at_limit(conn, tie.replace("LIMIT 2", "LIMIT 1"))
    assert cq.tie_at_limit(conn, tie.replace("ORDER BY n DESC", "ORDER BY 2 DESC"))      # posisi kolom
    assert not cq.tie_at_limit(conn, "SELECT title FROM papers ORDER BY title")          # tanpa LIMIT
