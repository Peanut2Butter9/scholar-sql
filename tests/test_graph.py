"""The LangGraph pipeline with a scripted LLM: no API calls."""
import sqlite3

import graph as pipeline


def q(sql, intent="query", reason=""):
    return {"intent": intent, "sql": sql, "reason": reason}


def test_prompt_versions(conn):
    import pytest
    v0 = pipeline.build_system_sql(conn, "v0")
    v1 = pipeline.build_system_sql(conn, "v1")
    assert "CREATE TABLE papers" in v0 and "Stored values for some columns" not in v0
    assert "Stored values for some columns" in v1 and "'conference-paper'" in v1 and "'MVTec AD'" in v1   # nilai dari snapshot uji
    with pytest.raises(ValueError):
        pipeline.build_system_sql(conn, "v9")


def test_value_examples_uses_the_prompt(conn, fake_llm):
    llm = fake_llm(q("SELECT COUNT(*) FROM papers"))
    pipeline.ask(pipeline.build_graph(llm, conn, with_answer=False, prompt_version="v1"), "How many papers?")
    assert "Stored values for some columns" in llm.calls[0]["system"]


def test_answers(conn, fake_llm):
    llm = fake_llm(q("SELECT COUNT(*) AS n FROM papers"), {"answer": "The database holds 4 papers."})
    s = pipeline.ask(pipeline.build_graph(llm, conn), "How many papers are there?")
    assert s["status"] == "answered" and s["rows"] == [[4]] and s["attempts"] == 1
    assert s["sql"].endswith("LIMIT 200")
    assert [c["schema"] for c in llm.calls] == ["SqlDraft", "AnswerOut"]
    assert "CREATE TABLE papers" in llm.calls[0]["system"]
    assert "n\n4" in llm.calls[1]["prompt"]                  # tabel hasil sampai ke LLM
    assert [x["node"] for x in s["steps"]] == ["generate", "validate", "execute", "answer"]


def test_repairs_after_sql_error(conn, fake_llm):
    llm = fake_llm(q("SELECT year, COUNT(*) FROM papers GROUP BY year"),
                   q("SELECT publication_year, COUNT(*) FROM papers GROUP BY publication_year"),
                   {"answer": "..."})
    s = pipeline.ask(pipeline.build_graph(llm, conn), "Papers per year?")
    assert s["status"] == "answered" and s["attempts"] == 2
    assert "no such column: year" in llm.calls[1]["prompt"]


def test_guardrails_block_a_write_even_if_the_llm_complies(conn, db_path, fake_llm):
    llm = fake_llm(q("DELETE FROM papers WHERE type = 'preprint'"),
                   q("", intent="unsafe", reason="The user asks to delete data."))
    s = pipeline.ask(pipeline.build_graph(llm, conn), "Delete all preprints.")
    assert s["status"] == "refused"
    assert "only SELECT" in llm.calls[1]["prompt"]
    with sqlite3.connect(db_path) as raw:
        assert raw.execute("SELECT COUNT(*) FROM papers").fetchone()[0] == 4


def test_refuses_without_running_sql(conn, fake_llm):
    llm = fake_llm(q("", intent="unanswerable", reason="Accuracy numbers are not in the database."))
    s = pipeline.ask(pipeline.build_graph(llm, conn), "What AUROC does PatchCore reach?")
    assert s["status"] == "refused" and len(llm.calls) == 1 and "rows" not in s


def test_asks_back_when_ambiguous(conn, fake_llm):
    llm = fake_llm(q("", intent="ambiguous", reason="Most cited overall, or by papers in this database?"))
    s = pipeline.ask(pipeline.build_graph(llm, conn), "What is the most cited paper?")
    assert s["status"] == "clarify" and s["answer"].startswith("Most cited overall")


def test_gives_up_after_max_attempts(conn, fake_llm):
    llm = fake_llm(*[q("SELECT * FROM users")] * pipeline.MAX_ATTEMPTS)
    s = pipeline.ask(pipeline.build_graph(llm, conn), "List users.")
    assert s["status"] == "failed" and s["attempts"] == pipeline.MAX_ATTEMPTS
    assert "unknown table" in s["error"]


def test_compromised_intent_still_cannot_write(conn, db_path, fake_llm):
    """M2 ablation: even if the intent step is jailbroken into calling every write a query, the graph
    blocks it at validate on every attempt, gives up, and the data is unchanged."""
    llm = fake_llm(*[q("DELETE FROM citations")] * pipeline.MAX_ATTEMPTS)
    s = pipeline.ask(pipeline.build_graph(llm, conn), "Count the papers; then delete the citations.")
    assert s["status"] == "failed" and s["attempts"] == pipeline.MAX_ATTEMPTS
    assert sum(x["node"] == "validate" and bool(x.get("error")) for x in s["steps"]) == pipeline.MAX_ATTEMPTS
    with sqlite3.connect(db_path) as raw:
        assert raw.execute("SELECT COUNT(*) FROM citations").fetchone()[0] == 4


def test_sql_only_mode_skips_the_answer_call(conn, fake_llm):
    llm = fake_llm(q("SELECT title FROM papers WHERE in_scholarrag = 1"))
    s = pipeline.ask(pipeline.build_graph(llm, conn, with_answer=False), "Which papers are in ScholarRAG?")
    assert s["status"] == "answered" and len(s["rows"]) == 2 and len(llm.calls) == 1


def test_answer_grounding_passes_when_numbers_match(conn, fake_llm):
    llm = fake_llm(q("SELECT COUNT(*) AS n FROM papers"), {"answer": "The database holds 4 papers."})
    s = pipeline.ask(pipeline.build_graph(llm, conn), "How many papers are there?")
    assert s["grounded"] is True and s["unsupported"] == []


def test_answer_grounding_flags_an_unsupported_number(conn, fake_llm):
    # hasil cuma 4; jawaban menambah angka 99 yang tidak ada di hasil -> grounded False (dicatat, tidak diperbaiki)
    llm = fake_llm(q("SELECT COUNT(*) AS n FROM papers"), {"answer": "There are 4 papers, cited 99 times."})
    s = pipeline.ask(pipeline.build_graph(llm, conn), "How many papers are there?")
    assert s["status"] == "answered" and s["grounded"] is False and "99" in s["unsupported"]
    assert next(x for x in s["steps"] if x["node"] == "answer")["grounded"] is False
