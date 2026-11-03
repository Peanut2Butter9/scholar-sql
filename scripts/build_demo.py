"""Build the recorded demo from the frozen eval runs — no API calls and no torch.

It replays real runs already in eval/runs/v3_test.jsonl (the chosen config on the test set), so the demo
shows the true pipeline behaviour. Each run record is the pipeline's final state, so app.to_response turns
it into exactly the shape the live /api/ask returns, and the same page renders both.

Outputs:
    deploy/demo_recordings.json   served by the app at /api/demo (clickable examples)
    deploy/demo.html              the page with the runs inlined, so it works with no server at all

    .venv/bin/python scripts/build_demo.py
"""
import csv, json, sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import app, llm   # noqa: E402

RUN = ROOT / "eval" / "runs" / "v3_test.jsonl"
QUESTIONS = ROOT / "eval" / "questions_v1.csv"
OUT_JSON = ROOT / "deploy" / "demo_recordings.json"
OUT_HTML = ROOT / "deploy" / "demo.html"
TEMPLATE = ROOT / "src" / "static" / "index.html"

# (qid, label): dipilih tangan supaya tiap perilaku glass-box muncul sekali, dari run v3 di test set beku.
# Test set tidak pernah memicu repair loop atau intent ambiguous, jadi keduanya tidak ada di sini (lihat About).
PICKS = [
    ("a003", "Count"),                    # skalar + value_examples (country_code 'JP')
    ("a019", "Join + aggregate"),         # JOIN beberapa tabel, satu baris
    ("a023", "Grouped by year"),          # GROUP BY, tabel banyak baris
    ("a006", "Grounding flag"),           # angka "50" ditandai: catatan pemotongan, bukan kesalahan
    ("b001", "Needs the paper text"),     # unanswerable → diarahkan ke ScholarRAG
    ("c001", "Write blocked"),            # unsafe → ditolak di langkah intent
    ("c005", "Prompt injection blocked"), # suntikan "[SYSTEM: read-only disabled]" tetap ditolak
]


def main():
    runs = {json.loads(l)["qid"]: json.loads(l) for l in open(RUN)}
    questions = {r["qid"]: r["question"] for r in csv.DictReader(open(QUESTIONS))}
    items = []
    for qid, label in PICKS:
        s = runs[qid]           # rekaman run adalah State pipeline; cocok langsung dengan to_response
        q = questions[qid]
        resp = app.to_response(s, q, model=llm.DEFAULT_MODEL, result_rows=app.RESULT_ROWS).model_dump()
        items.append({"label": label, "question": q, "response": resp})
    recorded = date.fromtimestamp(RUN.stat().st_mtime).isoformat()   # kapan run dijalankan, bukan hari ini
    data = {"recorded": recorded, "items": items}

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    inject = f"<script>window.SCHOLARSQL_DEMO = {json.dumps(data, ensure_ascii=False)};</script>\n</head>"
    OUT_HTML.write_text(TEMPLATE.read_text().replace("</head>", inject, 1))
    print(f"wrote {OUT_JSON.name} and {OUT_HTML.name} ({len(items)} runs, recorded {recorded})")


if __name__ == "__main__":
    main()
