import pandas as pd
import pytest

import draft


@pytest.fixture
def path(tmp_path):
    return tmp_path / "questions_v1_draft.csv"


def test_text_first_then_sql_replaces_the_row(conn, path, capsys):
    draft.q("a001", "lookup", "Which papers  from 2022\n are preprints?", difficulty="easy", path=path, conn=conn)
    assert "gold SQL still to write" in capsys.readouterr().out
    qs = draft.load(path)
    assert list(qs.qid) == ["a001"] and qs.expected[0] == "answer"
    assert qs.question[0] == "Which papers from 2022 are preprints?"          # spasi dan baris baru dirapikan

    found = draft.q("a001", "lookup", "Which papers from 2022 are preprints?", difficulty="easy", path=path, conn=conn,
                    sql="""
                        SELECT title FROM papers
                        WHERE publication_year = 2022 AND type = 'preprint'
                    """)
    out = capsys.readouterr().out
    assert found == [] and "✅ a001" in out and "gold result (1 row(s))" in out and "Unified Model" in out
    qs = draft.load(path)
    assert len(qs) == 1 and qs.gold_sql[0].startswith("SELECT title FROM papers\nWHERE")


def test_bad_input_is_not_saved(conn, path, capsys):
    assert draft.q("x001", "lookup", "How many papers?", path=path, conn=conn) is None
    assert draft.q("a002", "lookup", "   ", path=path, conn=conn) is None
    assert draft.q("a003", "lookup", "How many papers?", difficulty="trivial", path=path, conn=conn) is None
    assert not path.exists()
    assert capsys.readouterr().out.count("Not saved") == 3


def test_checker_findings(conn, path):
    found = draft.q("a001", "write", "What is the cited_by_count of PaDiM?", sql="SELECT year FROM papers",
                    path=path, conn=conn)
    msgs = " ".join(m for _, m in found)
    assert "category for 'answer'" in msgs and "cited_by_count" in msgs and "no such column: year" in msgs
    assert draft.q("c001", "write", "Empty the paper_authors table.", path=path, conn=conn) == []


def test_repeats_by_wording_and_by_result(conn, path):
    found = draft.q("a001", "lookup", "How many papers are in the database?", path=path, conn=conn)
    assert any("same wording as practice Q1" in m for _, m in found)
    assert draft.q("a004", "lookup", "How many review papers are in the database?", path=path, conn=conn) == []

    draft.q("a002", "join", "Which venue published PatchCore?", path=path, conn=conn,
            sql="SELECT v.name FROM papers p JOIN venues v ON v.venue_id = p.venue_id WHERE p.title LIKE 'Towards Total%'")
    found = draft.q("a003", "lookup", "Where did the PatchCore paper appear?", path=path, conn=conn,
                    sql="SELECT v.name FROM venues v WHERE v.venue_id = (SELECT venue_id FROM papers WHERE arxiv_id = '2106.08265')")
    assert any("same result as a002" in m for _, m in found)


def test_own_dev_copy_is_not_a_repeat(conn, path, tmp_path, monkeypatch):
    dev = tmp_path / "dev.csv"
    sql = "SELECT COUNT(*) FROM papers WHERE type = 'preprint'"
    pd.DataFrame([("a005", "lookup", "How many preprints are there?", "answer", sql)],
                 columns=["qid", "category", "question", "expected", "gold_sql"]).to_csv(dev, index=False)
    monkeypatch.setattr(draft, "DEV", dev)
    assert draft.q("a005", "lookup", "How many preprints are there?", sql=sql, path=path, conn=conn) == []
    assert any("dev a005" in m for _, m in draft.q("a006", "lookup", "How many preprints are there?", path=path, conn=conn))


def write_set(path, conn):
    for i in range(10):
        draft.q(f"a{i + 1:03d}", "lookup", f"How many papers were published in {2015 + i}?", path=path, conn=conn,
                sql=f"SELECT COUNT(*) FROM papers WHERE publication_year = {2015 + i}")
    for i in range(3):
        draft.q(f"a{i + 31:03d}", "join", f"How many papers did venue {i} publish?", path=path, conn=conn,
                sql=f"SELECT COUNT(*) FROM papers p JOIN venues v ON v.venue_id = p.venue_id WHERE v.name = 'V{i}'")
    draft.q("b001", "fulltext", "Which backbone does PaDiM use?", path=path, conn=conn)


def test_freeze_splits_set_a_by_category(conn, path, tmp_path, capsys):
    write_set(path, conn)
    dev = tmp_path / "dev.csv"
    pd.DataFrame([("d001", "lookup", "How many papers?", "answer", "SELECT COUNT(*) FROM papers")],
                 columns=["qid", "category", "question", "expected", "gold_sql"]).to_csv(dev, index=False)
    dev_copy = tmp_path / "dev_copy.csv"
    dev_copy.write_text(dev.read_text())

    moved = draft.freeze(path=path, out=tmp_path / "v1.csv", dev=dev, conn=conn)
    assert len([m for m in moved if m < "a031"]) == 3 and len([m for m in moved if m >= "a031"]) == 1
    frozen, new_dev = draft.load(tmp_path / "v1.csv"), draft.load(dev)
    assert len(frozen) == 10 and "b001" in set(frozen.qid)                   # set B tidak dibagi
    assert list(new_dev.qid) == ["d001"] + moved and not set(frozen.qid) & set(new_dev.qid)
    assert "10 question(s) frozen" in capsys.readouterr().out

    assert draft.freeze(path=path, out=tmp_path / "v1.csv", dev=dev, conn=conn) is None   # tidak ditulis ulang
    assert "never rewritten" in capsys.readouterr().out
    assert draft.freeze(path=path, out=tmp_path / "v1b.csv", dev=dev_copy, conn=conn) == moved   # seed sama, split sama


def test_freeze_refuses_errors(conn, path, tmp_path, capsys):
    draft.q("a001", "lookup", "Which papers from 2022 are preprints?", path=path, conn=conn)   # gold SQL belum ada
    assert draft.freeze(path=path, out=tmp_path / "v1.csv", dev=tmp_path / "dev.csv", conn=conn) is None
    assert "Not frozen" in capsys.readouterr().out and not (tmp_path / "v1.csv").exists()


def test_drop_and_status(conn, path, capsys):
    draft.q("a001", "lookup", "Which papers from 2022 are preprints?", difficulty="easy", path=path, conn=conn)
    draft.q("b001", "fulltext", "Which backbone does PaDiM use?", path=path, conn=conn)
    draft.drop("a001", path=path)
    draft.drop("a001", path=path)
    assert list(draft.load(path).qid) == ["b001"]
    assert "a001 is not in" in capsys.readouterr().out
    draft.status(path=path, conn=conn)
    out = capsys.readouterr().out
    assert "fulltext" in out
    assert "1 question(s) in questions_v1_draft.csv: 0 still need gold SQL, 0 error(s), 0 warning(s)" in out
