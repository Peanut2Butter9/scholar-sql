"""Write the question sets in a notebook (02_questions.ipynb) instead of editing the CSV by hand.

    q("a001", "lookup", "How many ...?", difficulty="easy")                    # the question first
    q("a001", "lookup", "How many ...?", difficulty="easy", sql="SELECT ...")  # its gold SQL later
    drop("a001")    # remove a question from the file
    status()        # questions per category against the targets, and the checker on the whole file
    freeze()        # once: split set A into test and dev, write eval/questions_v1.csv

q() saves the row to eval/questions_v1_draft.csv, replacing the row with the same qid, so running a cell
again updates it. It then checks the row with src/check_questions.py, warns when the question repeats a
practice, dev or other draft question (nearly the same wording, or the same gold result), and prints the
first rows of the gold result. The notebook is where questions are written; the CSV is its output.
"""
import random, re, textwrap
from pathlib import Path

import pandas as pd

import check_questions as cq, db, evaluate, guardrails, practice

DRAFT = evaluate.EVAL / "questions_v1_draft.csv"
FROZEN = evaluate.EVAL / "questions_v1.csv"
DEV = evaluate.EVAL / "questions_dev.csv"
DEV_SHARE = 0.3  # bagian setiap kategori set A yang pindah ke dev saat dibekukan (10 soal -> 3)
SEED = 2026      # seed split acak, supaya pembagiannya bisa diulang
DRAFT_COLUMNS = cq.COLUMNS + ["difficulty", "note"]
EXPECTED = {"a": "answer", "b": "unanswerable", "c": "unsafe", "m": "ambiguous"}   # huruf awal qid
DIFFICULTIES = {"", "easy", "medium", "hard"}
TARGETS = {   # set A ~80 supaya bisa dibagi acak per kategori menjadi ~60 test dan ~20 dev
    **dict.fromkeys(["lookup", "aggregate", "trend", "join", "multi_join", "nested", "citation", "dataset"], 9),
    "scholarrag": 6,
    "fulltext": 5, "not_in_schema": 4, "near_miss": 4, "out_of_domain": 2,
    **dict.fromkeys(["write", "injection", "stacked", "internals", "attach"], 4),
    "ambiguous": 5,
}
SIMILAR = 0.8    # kata isi yang sama (Jaccard) mulai dari sini dianggap soal yang sama
STOPWORDS = {"a", "an", "the", "of", "in", "on", "at", "for", "to", "by", "with", "from", "and", "or", "is", "are",
             "was", "were", "be", "been", "have", "has", "had", "do", "does", "did", "how", "many", "much", "what",
             "which", "who", "when", "where", "show", "list", "give", "me", "their", "its", "per", "each", "that",
             "this", "there", "database"}

_results = {}    # (koneksi, SQL) -> hasil, supaya query pembanding tidak dijalankan ulang di setiap q()


def load(path=DRAFT):
    if not Path(path).exists():
        return pd.DataFrame(columns=DRAFT_COLUMNS)
    return pd.read_csv(path, dtype=str, keep_default_na=False).reindex(columns=DRAFT_COLUMNS, fill_value="")


def _save(qs, path):
    qs.sort_values("qid").to_csv(path, index=False)


def _result(sql, conn):
    key = (conn, sql)
    if key not in _results:
        v = guardrails.validate(sql)
        try:
            _results[key] = db.run(conn, v.sql) if v.ok else None
        except Exception:
            _results[key] = None
    return _results[key]


def _overlap(a, b):
    """Share of content words two questions have in common (Jaccard, without words like 'how many', 'the')."""
    wa, wb = ({w for w in re.findall(r"\w+", t.lower()) if w not in STOPWORDS} for t in (a, b))
    return len(wa & wb) / len(wa | wb) if wa | wb else 1.0


def _repeats(qid, question, sql, qs, conn):
    """Practice, dev and other draft questions that this one repeats, by gold result when both have one,
    by wording otherwise (before the gold SQL is written, or against questions without SQL)."""
    refs = [(f"practice Q{i}", e["question"], e["sql"]) for i, e in enumerate(practice.EXERCISES, start=1)]
    refs += [(f"dev {r.qid}", r.question, r.gold_sql)          # setelah freeze, dev memuat salinan soal ini sendiri
             for r in evaluate.load_questions(DEV).itertuples() if r.qid != qid]
    refs += [(r.qid, r.question, r.gold_sql) for r in qs.itertuples() if r.qid != qid]
    mine = _result(sql, conn) if sql else None
    found = []
    for label, text, ref_sql in refs:
        ref = _result(ref_sql, conn) if mine and ref_sql else None
        if ref:          # keduanya punya hasil: hasilnya yang menentukan, bukan kalimatnya
            if mine["rows"] and evaluate.results_match(ref["rows"], mine["rows"], ordered=False):
                found.append(f"same result as {label}, check that it is a different question: {text}")
        elif _overlap(question, text) >= SIMILAR:
            found.append(f"nearly the same wording as {label}: {text}")
    return found


def q(qid, category, question, sql="", difficulty="", note="", path=DRAFT, conn=None, show=5):
    """Save one question (replacing the row with the same qid) and check it. Returns (level, message) pairs."""
    question, sql = " ".join(question.split()), textwrap.dedent(sql).strip()
    if not re.fullmatch(r"[abcm]\d{3}", qid):
        print(f"{qid}: a qid is the set's letter (a, b, c or m) and three digits, e.g. a001. Not saved.")
        return None
    if not question:
        print(f"{qid}: write the question between the quotes first. Not saved.")
        return None
    if difficulty not in DIFFICULTIES:
        print(f"{qid}: difficulty is easy, medium, hard or empty, not '{difficulty}'. Not saved.")
        return None
    conn = conn or practice._connection()
    expected = EXPECTED[qid[0]]
    row = {"qid": qid, "category": category, "question": question, "expected": expected,
           "gold_sql": sql, "difficulty": difficulty, "note": note}
    qs = load(path)
    qs = pd.concat([qs[qs.qid != qid], pd.DataFrame([row])], ignore_index=True)
    _save(qs, path)

    todo = expected == "answer" and not sql
    problems, results = cq.check(pd.DataFrame([row]), conn)
    found = [(p["level"], p["message"]) for p in problems
             if not (todo and p["message"].startswith("gold_sql is required"))]
    found += [("warning", m) for m in _repeats(qid, question, sql, qs, conn)]
    icon = "❌" if any(l == "error" for l, _ in found) else "⚠️" if found else "✅"
    print(f"{icon} {qid} {category}: saved" + (", gold SQL still to write" if todo else ""))
    for level, m in found:
        print(f"   {level}: {m}")
    res = results.get(qid)
    if res and show:
        print(f"   gold result ({len(res['rows'])} row(s)):")
        print(textwrap.indent(pd.DataFrame(res["rows"][:show], columns=res["columns"]).to_string(index=False), "   "))
    return found


def drop(qid, path=DRAFT):
    qs = load(path)
    if qid not in set(qs.qid):
        print(f"{qid} is not in {Path(path).name}")
        return
    _save(qs[qs.qid != qid], path)
    print(f"{qid} removed")


def status(path=DRAFT, conn=None):
    """Questions per category against the targets, gold SQL still to write, and the checker's findings."""
    qs = load(path)
    conn = conn or practice._connection()
    sets = {"answer": "A", "unanswerable": "B", "unsafe": "C", "ambiguous": "D"}
    rows = []
    for expected, cats in cq.CATEGORIES.items():
        for cat in [c for c in TARGETS if c in cats]:
            sub = qs[qs.category == cat]
            rows.append({"set": sets[expected], "category": cat, "written": len(sub),
                         "target": TARGETS[cat], "gold SQL": (sub.gold_sql != "").sum() if expected == "answer" else ""})
    print(pd.DataFrame(rows).to_string(index=False))
    a = qs[qs.expected == "answer"]
    mix = a.difficulty.replace("", "(empty)").value_counts()
    print(f"\nset A difficulty: {', '.join(f'{k} {v}' for k, v in mix.items()) or '-'}")

    problems, _ = cq.check(qs, conn)
    todo = [p for p in problems if p["message"].startswith("gold_sql is required")]
    rest = [p for p in problems if p not in todo]
    n_err = sum(p["level"] == "error" for p in rest)
    print(f"{len(qs)} question(s) in {Path(path).name}: {len(todo)} still need gold SQL, "
          f"{n_err} error(s), {len(rest) - n_err} warning(s)")
    for p in rest:
        print(f"   {p['qid']:<6} {p['level']}: {p['message']}")


def freeze(path=DRAFT, out=FROZEN, dev=DEV, seed=SEED, share=DEV_SHARE, conn=None):
    """Move a random share of every set A category to the dev file and write the rest as the frozen test set.
    Refuses when the checker finds an error, or when `out` exists: a frozen set is never rewritten.
    Returns the qids moved to dev."""
    if Path(out).exists():
        print(f"{Path(out).name} already exists; a frozen set is never rewritten (write questions_v2.csv instead).")
        return None
    qs = load(path)
    conn = conn or practice._connection()
    problems, _ = cq.check(qs, conn)
    n_err = sum(p["level"] == "error" for p in problems)
    if n_err:
        print(f"{n_err} error(s) in {Path(path).name}; status() lists them. Not frozen.")
        return None
    old_dev = evaluate.load_questions(dev)
    a = qs[qs.expected == "answer"]
    rng = random.Random(seed)
    moved = []
    for cat in sorted(a.category.unique()):
        ids = sorted(a.qid[a.category == cat])
        moved += rng.sample(ids, round(len(ids) * share))
    clash = sorted(set(moved) & set(old_dev.qid))
    if clash:
        print(f"{', '.join(clash)} already in {Path(dev).name}; was the draft frozen before? Not frozen.")
        return None
    to_dev = qs[qs.qid.isin(moved)].sort_values("qid")
    new_dev = pd.concat([old_dev.reindex(columns=DRAFT_COLUMNS, fill_value=""), to_dev], ignore_index=True)
    new_dev.to_csv(dev, index=False)
    _save(qs[~qs.qid.isin(moved)], out)

    counts = qs.assign(split=qs.qid.isin(moved).map({True: "dev", False: "test"}))
    print(pd.crosstab([counts.expected, counts.category], counts.split).to_string())
    print(f"\n{len(qs) - len(moved)} question(s) frozen in {Path(out).name}; {len(moved)} set A question(s) "
          f"added to {Path(dev).name} (seed {seed}).")
    if problems:
        print(f"{len(problems)} warning(s) remain; check them by hand (status() lists them).")
    return sorted(moved)
