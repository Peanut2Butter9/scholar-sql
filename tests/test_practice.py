import pytest

import practice


@pytest.mark.parametrize("n", range(1, len(practice.EXERCISES) + 1))
def test_reference_answers_pass_their_own_check(conn, n, capsys):
    assert practice.check(n, practice.EXERCISES[n - 1]["sql"], conn=conn)
    assert f"✅ Q{n}" in capsys.readouterr().out


@pytest.mark.parametrize("n, sql, reason", [
    (1, "SELECT COUNT(*), 1 FROM papers", "expected 1 column(s), got 2"),
    (2, "SELECT title, cited_by_count FROM papers ORDER BY cited_by_count LIMIT 5", "wrong order"),
    (5, "SELECT type, COUNT(*) FROM papers", "row(s), got 1"),
    (3, "SELECT COUNT(*) FROM papers WHERE publication_year = 2022", "different values"),
    (1, "SELECT COUNT(*) FROM paper", "does not run"),
    (1, "DELETE FROM papers", "only SELECT"),
    (1, "   ", "write your SQL"),
])
def test_wrong_answers_explain_why(conn, capsys, n, sql, reason):
    assert not practice.check(n, sql, conn=conn)
    assert reason in capsys.readouterr().out


def test_helpers(conn, capsys):
    practice.schema("citations")
    practice.hint(7)
    out = capsys.readouterr().out
    assert "citing_id TEXT NOT NULL" in out and "100.0" in out
    assert practice.run("SELECT COUNT(*) AS n FROM papers", conn=conn).n[0] == 4
    with pytest.raises(ValueError):
        practice.solution(99)
