import pytest

import db


@pytest.fixture
def db_path(tmp_path):
    """A tiny database with the real schema: 4 papers, 3 authors, 2 institutions."""
    p = tmp_path / "scholar.db"
    conn = db.create(p)
    conn.executemany("INSERT INTO venues VALUES (?,?,?,?,?)", [
        ("S1", "Computer Vision and Pattern Recognition", "conference", None, "IEEE"),
        ("S2", "arXiv (Cornell University)", "repository", None, "Cornell University")])
    conn.executemany("INSERT INTO papers VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
        ("W1", "Towards Total Recall in Industrial Anomaly Detection", "PatchCore ...", 2022, "2022-06-01",
         "conference-paper", "S1", "10.1109/cvpr52688.2022.01392", "2106.08265", 1500, 1, 1),
        ("W2", "PaDiM: a Patch Distribution Modeling Framework", None, 2021, "2021-01-10",
         "conference-paper", "S1", None, "2011.08785", 1200, 1, 0),
        ("W3", "A Unified Model for Multi-class Anomaly Detection", "UniAD ...", 2022, "2022-11-01",
         "preprint", "S2", None, "2206.03687", 600, 1, 1),
        ("W4", "Dinomaly: The Less Is More Philosophy", "Dinomaly ...", 2025, "2025-06-10",
         "conference-paper", "S1", None, "2405.14325", 90, 0, 0)])
    conn.executemany("INSERT INTO authors VALUES (?,?,?)", [
        ("A1", "Karsten Roth", None), ("A2", "Thomas Defard", None), ("A3", "Zhiyuan You", None)])
    conn.executemany("INSERT INTO institutions VALUES (?,?,?,?)", [
        ("I1", "University of Tübingen", "DE", "education"), ("I2", "Shanghai Jiao Tong University", "CN", "education")])
    conn.executemany("INSERT INTO paper_authors VALUES (?,?,?,?)", [
        ("W1", "A1", 1, 1), ("W2", "A2", 1, 1), ("W3", "A3", 1, 1), ("W4", "A3", 2, 0), ("W4", "A1", 1, 0)])
    conn.executemany("INSERT INTO affiliations VALUES (?,?,?)", [
        ("W1", "A1", "I1"), ("W3", "A3", "I2"), ("W4", "A3", "I2"), ("W4", "A1", "I1")])
    conn.executemany("INSERT INTO topics VALUES (?,?,?,?)", [
        ("T1", "Industrial Vision Systems and Defect Detection", "Computer Vision and Pattern Recognition", "Computer Science")])
    conn.executemany("INSERT INTO paper_topics VALUES (?,?,?,?)", [(w, "T1", 0.99, 1) for w in ("W1", "W2", "W3", "W4")])
    conn.executemany("INSERT INTO citations VALUES (?,?)", [("W1", "W2"), ("W3", "W1"), ("W3", "W2"), ("W4", "W1")])
    conn.executemany("INSERT INTO paper_datasets VALUES (?,?)", [
        ("W1", "MVTec AD"), ("W3", "MVTec AD"), ("W4", "MVTec AD"), ("W4", "VisA")])
    conn.commit()
    conn.close()
    return p


@pytest.fixture
def conn(db_path):
    c = db.connect(db_path)
    yield c
    c.close()


class FakeLLM:
    """Returns scripted `parsed` outputs in order and records what it was asked."""

    def __init__(self, *outputs):
        self.outputs, self.calls = list(outputs), []

    def __call__(self, system, prompt, schema):
        self.calls.append({"schema": schema.__name__, "system": system, "prompt": prompt})
        return {"parsed": self.outputs.pop(0), "latency_s": 0.0, "tokens_in": 100, "tokens_out": 10}


@pytest.fixture
def fake_llm():
    return FakeLLM
