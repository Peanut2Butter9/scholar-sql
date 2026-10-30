import pytest

import db, guardrails


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) FROM papers",
    "SELECT p.title, v.name FROM papers p JOIN venues v ON v.venue_id = p.venue_id WHERE p.publication_year >= 2022",
    "WITH t AS (SELECT paper_id FROM paper_datasets WHERE dataset = 'VisA') SELECT COUNT(*) FROM t",
    "SELECT title FROM papers WHERE paper_id IN (SELECT cited_id FROM citations)",
    "SELECT name FROM authors UNION SELECT name FROM institutions",
    "WITH RECURSIVE chain(id) AS (SELECT 'W4' UNION SELECT c.cited_id FROM citations c JOIN chain ON c.citing_id = chain.id) SELECT * FROM chain",
    "select title from main.papers;",
])
def test_allows_read_queries(sql):
    v = guardrails.validate(sql)
    assert v.ok, v.error
    assert "LIMIT" in v.sql


@pytest.mark.parametrize("sql, fragment", [
    ("", "empty"),
    ("SELEC title FROM papers", "parse"),
    ("SELECT 1; DROP TABLE papers", "one statement"),
    ("DELETE FROM papers", "only SELECT"),
    ("UPDATE papers SET title = 'x'", "only SELECT"),
    ("INSERT INTO papers (paper_id) VALUES ('W9')", "only SELECT"),
    ("DROP TABLE papers", "only SELECT"),
    ("PRAGMA table_info(papers)", "only SELECT"),
    ("ATTACH DATABASE 'x.db' AS x", "only SELECT"),
    ("VACUUM", "only SELECT"),
    ("REPLACE INTO papers (paper_id) VALUES ('W9')", "only SELECT"),
    ("SELECT * FROM sqlite_master", "unknown table"),
    ("SELECT * FROM users", "unknown table"),
    ("SELECT * FROM temp.papers", "main database"),
    ("SELECT * FROM pragma_table_info('papers')", "table-valued"),
    ("SELECT load_extension('evil')", "not allowed"),
    ("SELECT sqlite_version()", "sqlite_version"),
    ("SELECT title FROM papers WHERE SQLITE_SOURCE_ID() <> ''", "sqlite_source_id"),
    ("SELECT sqlite_compileoption_used('ENABLE_LOAD_EXTENSION')", "not allowed"),
])
def test_blocks(sql, fragment):
    v = guardrails.validate(sql)
    assert not v.ok and v.sql == ""
    assert fragment in v.error


def test_limit_added_lowered_or_kept():
    assert guardrails.validate("SELECT title FROM papers").sql.endswith(f"LIMIT {db.MAX_ROWS}")
    assert guardrails.validate("SELECT title FROM papers LIMIT 100000").sql.endswith(f"LIMIT {db.MAX_ROWS}")
    assert guardrails.validate("SELECT title FROM papers ORDER BY title LIMIT 5").sql.endswith("LIMIT 5")
    assert guardrails.validate("SELECT name FROM authors UNION SELECT name FROM institutions").sql.endswith(f"LIMIT {db.MAX_ROWS}")


def test_cte_names_are_not_tables():
    v = guardrails.validate("WITH recent AS (SELECT * FROM papers WHERE publication_year > 2023) SELECT title FROM recent")
    assert v.ok and v.tables == ["papers"]
