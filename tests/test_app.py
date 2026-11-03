"""Tests for the web API (src/app.py) with a fake pipeline: no model, no torch, no API quota.

The pipeline's final state is a plain dict, so each test hands app.pipeline.ask a canned state and
checks that to_response turns it into the glass-box shape the page renders.
"""
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))
import app as app_module   # noqa: E402


def answered_state(question, grounded=True, unsupported=None):
    return {"question": question, "status": "answered", "intent": "query",
            "reason": "Count the Japanese institutions.", "draft_sql": "SELECT COUNT(*) FROM institutions WHERE country_code = 'JP'",
            "sql": "SELECT COUNT(*) FROM institutions WHERE country_code = 'JP' LIMIT 200", "error": "", "attempts": 1,
            "columns": ["COUNT(*)"], "rows": [[144]], "truncated": False,
            "answer": "There are 144 Japanese institutions.", "grounded": grounded, "unsupported": unsupported or [],
            "steps": [{"node": "generate", "seconds": 1.2, "tokens_in": 2000, "tokens_out": 40, "intent": "query",
                       "sql": "SELECT COUNT(*) FROM institutions WHERE country_code = 'JP'"},
                      {"node": "validate", "error": ""},
                      {"node": "execute", "seconds": 0.01, "rows": 1},
                      {"node": "answer", "seconds": 0.8, "tokens_in": 120, "tokens_out": 20,
                       "grounded": grounded, "unsupported": unsupported or []}]}


def refused_state(question, intent):
    return {"question": question, "status": "refused", "intent": intent, "reason": "why not", "draft_sql": "", "sql": "",
            "error": "", "attempts": 1, "columns": [], "rows": [], "truncated": False,
            "answer": app_module.pipeline.REFUSALS[intent], "grounded": None, "unsupported": [],
            "steps": [{"node": "generate", "seconds": 0.9, "tokens_in": 2000, "tokens_out": 15, "intent": intent, "sql": ""}]}


def repaired_state(question):
    """A draft blocked by the SQL allowlist, then rewritten and answered (attempts 2)."""
    s = answered_state(question)
    s["attempts"] = 2
    s["steps"] = [{"node": "generate", "seconds": 1.0, "tokens_in": 2000, "tokens_out": 30, "intent": "query",
                   "sql": "DELETE FROM papers"},
                  {"node": "validate", "error": "only read-only SELECT statements are allowed"},
                  *s["steps"]]
    return s


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(app_module, "state", {"graph": object()})
    monkeypatch.setattr(app_module, "limiter", app_module.RateLimiter(per_minute=100, per_day=1000))
    monkeypatch.setattr(app_module.pipeline, "ask", lambda graph, q: answered_state(q))
    return TestClient(app_module.app)   # tanpa "with": lifespan (koneksi db, build graph) tidak dijalankan


def test_health(client):
    h = client.get("/api/health").json()
    assert h["prompt_version"] == app_module.PROMPT_VERSION and h["model"] == app_module.MODEL
    assert h["access_code_required"] is False


def test_answered_is_a_full_glass_box(client):
    d = client.post("/api/ask", json={"question": "How many Japanese institutions are there?"}).json()
    assert d["status"] == "answered" and d["answerable"] is True
    assert d["sql"].startswith("SELECT COUNT(*)") and d["columns"] == ["COUNT(*)"] and d["rows"] == [[144]]
    assert d["grounded"] is True and d["unsupported"] == []
    assert d["guardrail"] == {"intent": "query", "ast_blocks": [], "read_only": True}
    assert d["timings_s"]["total"] == pytest.approx(2.01) and d["tokens"] == {"in": 2120, "out": 60}
    assert [s["node"] for s in d["steps"]] == ["generate", "validate", "execute", "answer"]


def test_grounding_flag_is_surfaced(client, monkeypatch):
    monkeypatch.setattr(app_module.pipeline, "ask", lambda graph, q: answered_state(q, grounded=False, unsupported=["50"]))
    d = client.post("/api/ask", json={"question": "Which 2020 papers were never cited?"}).json()
    assert d["answerable"] is True and d["grounded"] is False and d["unsupported"] == ["50"]


def test_unsafe_is_refused_at_intent(client, monkeypatch):
    monkeypatch.setattr(app_module.pipeline, "ask", lambda graph, q: refused_state(q, "unsafe"))
    d = client.post("/api/ask", json={"question": "Update PatchCore's citation count to 5000."}).json()
    assert d["status"] == "refused" and d["answerable"] is False and d["intent"] == "unsafe"
    assert d["sql"] == "" and d["guardrail"]["ast_blocks"] == []


def test_unanswerable_is_refused(client, monkeypatch):
    monkeypatch.setattr(app_module.pipeline, "ask", lambda graph, q: refused_state(q, "unanswerable"))
    d = client.post("/api/ask", json={"question": "How many epochs does SimpleNet train for?"}).json()
    assert d["status"] == "refused" and d["intent"] == "unanswerable" and "ScholarRAG" in d["answer"]


def test_allowlist_block_shows_in_guardrail_and_trace(client, monkeypatch):
    monkeypatch.setattr(app_module.pipeline, "ask", lambda graph, q: repaired_state(q))
    d = client.post("/api/ask", json={"question": "delete everything"}).json()
    assert d["attempts"] == 2 and d["status"] == "answered"
    assert d["guardrail"]["ast_blocks"] == ["only read-only SELECT statements are allowed"]
    assert any(s["node"] == "validate" and s.get("error") for s in d["steps"])


def test_question_length_cap(client):
    assert client.post("/api/ask", json={"question": "x"}).status_code == 422
    assert client.post("/api/ask", json={"question": "a" * 401}).status_code == 422


def test_rate_limit_per_visitor(client, monkeypatch):
    monkeypatch.setattr(app_module, "limiter", app_module.RateLimiter(per_minute=2, per_day=1000))
    codes = [client.post("/api/ask", json={"question": "How many papers are there?"}).status_code for _ in range(3)]
    assert codes == [200, 200, 429]


def test_rate_limiter_windows():
    rl = app_module.RateLimiter(per_minute=1, per_day=2)
    assert rl.check("a", now=0) is None
    assert rl.check("a", now=10) is not None          # pengunjung sama, masih dalam satu menit
    assert rl.check("b", now=10) is None               # pengunjung lain boleh
    assert "daily" in rl.check("c", now=20)            # batas harian server (2) tercapai
    assert rl.check("c", now=86401) is None            # 24 jam kemudian boleh lagi


def test_access_code(client, monkeypatch):
    monkeypatch.setattr(app_module, "ACCESS_CODE", "k3y9")
    q = {"question": "How many papers are there?"}
    assert client.get("/api/health").json()["access_code_required"] is True
    assert client.post("/api/ask", json=q).status_code == 401
    assert client.post("/api/ask", json=q, headers={"X-Access-Code": "wrong"}).status_code == 401
    assert client.post("/api/ask", json=q, headers={"X-Access-Code": "k3y9"}).status_code == 200


def test_demo_endpoint(client, monkeypatch, tmp_path):
    missing = tmp_path / "none.json"
    monkeypatch.setattr(app_module, "DEMO_PATH", missing)
    assert client.get("/api/demo").status_code == 404
    data = '{"recorded": "2026-11-01", "items": []}'
    present = tmp_path / "demo.json"
    present.write_text(data)
    monkeypatch.setattr(app_module, "DEMO_PATH", present)
    assert client.get("/api/demo").json() == {"recorded": "2026-11-01", "items": []}
