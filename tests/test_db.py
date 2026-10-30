"""The read-only connection must hold even when SQL skips the guardrails."""
import sqlite3

import pytest

import db


def test_schema_text_has_tables_and_comments():
    text = db.schema_text()
    assert set(db.table_names()) == {"venues", "papers", "authors", "institutions", "paper_authors",
                                     "affiliations", "topics", "paper_topics", "citations", "paper_datasets"}
    assert "CREATE TABLE papers" in text and "-- 1 = first author" in text
    assert "CREATE INDEX" not in text


def test_run_returns_rows(conn):
    res = db.run(conn, "SELECT publication_year, COUNT(*) FROM papers GROUP BY 1 ORDER BY 1")
    assert res["rows"] == [[2021, 1], [2022, 2], [2025, 1]] and not res["truncated"]


def test_row_cap(conn):
    res = db.run(conn, "SELECT * FROM paper_authors", max_rows=2)
    assert len(res["rows"]) == 2 and res["truncated"]


@pytest.mark.parametrize("sql", [
    "DELETE FROM papers",
    "UPDATE papers SET title = 'x'",
    "INSERT INTO authors VALUES ('A9', 'x', NULL)",
    "DROP TABLE papers",
    "CREATE TABLE x (a)",
    "PRAGMA query_only = OFF",
    "ATTACH DATABASE ':memory:' AS m",
    "SELECT * FROM sqlite_master",
    "SELECT sqlite_version()",
    "SELECT sqlite_compileoption_get(0)",
])
def test_writes_and_internals_denied(conn, db_path, sql):
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute(sql)
    with sqlite3.connect(db_path) as raw:
        assert raw.execute("SELECT COUNT(*) FROM papers").fetchone()[0] == 4


def test_timeout(conn):
    with pytest.raises(db.QueryTimeout):
        db.run(conn, "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM r) SELECT COUNT(*) FROM r",
               timeout_s=0.2)
    assert db.run(conn, "SELECT COUNT(*) FROM papers")["rows"] == [[4]]   # koneksi masih bisa dipakai


def test_missing_database(tmp_path):
    with pytest.raises(FileNotFoundError):
        db.connect(tmp_path / "nope.db")
