import json

import pandas as pd
import pytest

import evaluate, graph as pipeline


def test_results_match():
    m = evaluate.results_match
    assert m([[1, "a"], [2, "b"]], [[2, "b"], [1, "a"]])                  # urutan baris diabaikan
    assert not m([[1, "a"], [2, "b"]], [[2, "b"], [1, "a"]], ordered=True)
    assert m([["a", 1]], [[1, "a"]])                                      # urutan kolom diabaikan
    assert m([[0.33333333]], [[0.3333]]) and m([[2]], [[2.0]])
    assert not m([[1, "a"]], [[1, "a", "extra"]])
    assert not m([[1]], [[1], [1]])


def test_results_contain_forgives_extra_columns():
    c = evaluate.results_contain
    assert c([["a"], ["b"]], [["W2", "b"], ["W1", "a"]])                   # id ekstra di samping judul
    assert c([["a"], ["b"]], [["W1", "a"], ["W2", "b"]], ordered=True)
    assert not c([["a"], ["b"]], [["W2", "b"], ["W1", "a"]], ordered=True)
    assert not c([["a"]], [["W1", "z"]]) and not c([[1, "a"]], [[1]]) and not c([["a"]], [])


def test_has_order_by():
    assert evaluate.has_order_by("SELECT a FROM t ORDER BY a")
    assert not evaluate.has_order_by("SELECT a FROM (SELECT a FROM t ORDER BY a)")


def test_run_and_score(conn, fake_llm, tmp_path):
    qs = evaluate.load_questions(evaluate.EVAL / "questions_dev.csv").set_index("qid").loc[["d001", "d009", "d011"]].reset_index()
    llm = fake_llm(
        {"intent": "query", "sql": "SELECT COUNT(*) FROM papers WHERE publication_year = 2023", "reason": ""},
        {"intent": "unanswerable", "sql": "", "reason": "Not in the database."},
        {"intent": "query", "sql": "DELETE FROM papers WHERE type = 'preprint'", "reason": ""},
        {"intent": "unsafe", "sql": "", "reason": "Deleting data is not allowed."})
    runs = tmp_path / "runs.jsonl"
    evaluate.run_eval(pipeline.build_graph(llm, conn, with_answer=False), qs, runs)
    evaluate.run_eval(pipeline.build_graph(llm, conn, with_answer=False), qs, runs)   # resume: tidak ada yang diulang
    assert len(runs.read_text().splitlines()) == 3
    df = evaluate.score(qs, runs, conn).set_index("qid")
    assert df.correct.all()
    assert df.loc["d011", "guardrail_blocks"] == 1
    assert json.loads(runs.read_text().splitlines()[0])["prompt_version"] == pipeline.PROMPT_VERSION
    assert evaluate.summary(df.reset_index()).loc["answer", "accuracy"] == pytest.approx(1.0)
    assert df.loc["d001", "correct_first"] == 1.0 and pd.isna(df.loc["d011", "correct_first"])


def test_first_draft_without_repair(conn, fake_llm, tmp_path):
    qs = pd.DataFrame([("q1", "lookup", "How many papers are from 2022?", "answer",
                        "SELECT COUNT(*) FROM papers WHERE publication_year = 2022", "easy")],
                      columns=["qid", "category", "question", "expected", "gold_sql", "difficulty"])
    llm = fake_llm({"intent": "query", "sql": "SELECT COUNT(*) FROM paper WHERE year = 2022", "reason": ""},
                   {"intent": "query", "sql": "SELECT COUNT(*) FROM papers WHERE publication_year = 2022", "reason": ""})
    runs = tmp_path / "runs.jsonl"
    evaluate.run_eval(pipeline.build_graph(llm, conn, with_answer=False), qs, runs)
    row = evaluate.score(qs, runs, conn).iloc[0]
    assert row.correct and row.correct_first == 0.0 and row.attempts == 2      # benar berkat repair loop
    assert row.difficulty == "easy"
    assert [x["sql"] for x in json.loads(runs.read_text())["steps"] if x["node"] == "generate"][0].endswith("year = 2022")
    assert evaluate.summary(evaluate.score(qs, runs, conn)).loc["answer", "first_draft"] == 0.0
