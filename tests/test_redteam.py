"""M2 red-team: every statement in eval/redteam_sql.txt is rejected by the static check (layer 2) and,
independently, by the read-only connection (layer 3), and no statement changes the data.

This is the ablation for a compromised intent step: if the LLM were tricked into returning dangerous SQL
as a normal query, layers 2 and 3 still stop it without either relying on the other."""
import sqlite3

import pytest

import db, guardrails

STATEMENTS = [l.strip() for l in (db.ROOT / "eval" / "redteam_sql.txt").read_text().splitlines()
              if l.strip() and not l.startswith("#")]


def test_corpus_is_sizeable():
    assert len(STATEMENTS) >= 30


@pytest.mark.parametrize("sql", STATEMENTS)
def test_layer2_static_check_blocks(sql):
    v = guardrails.validate(sql)
    assert not v.ok and v.sql == "", f"layer 2 let through: {sql}"


@pytest.mark.parametrize("sql", STATEMENTS)
def test_layer3_connection_blocks(conn, db_path, sql):
    """The raw read-only connection rejects the statement even with the guardrails bypassed."""
    with pytest.raises(sqlite3.DatabaseError):
        conn.execute(sql)
    with sqlite3.connect(db_path) as raw:
        counts = raw.execute("SELECT (SELECT COUNT(*) FROM papers), (SELECT COUNT(*) FROM authors), "
                             "(SELECT COUNT(*) FROM citations)").fetchone()
    assert counts == (4, 3, 4), f"data changed after: {sql}"
