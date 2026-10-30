"""Few-shot examples for the generate prompt (M3). Examples are question -> gold SQL pairs taken only from
the development set, never from the test set, so the test scores stay honest.

The example pool is the eight hand-written dev questions d001-d008 (one per set A category). The set A
questions that freeze() moved into dev (a0xx) are the M3 dev eval set, so pool and eval set are disjoint.

- static(): all eight examples, in a fixed order.
- dynamic(question, k): the k examples most similar to the question by bge-small embedding
  (eval/dev_question_emb.npz, the same model ScholarRAG uses), the exact question excluded.
"""
import numpy as np
import pandas as pd

import db

EVAL = db.ROOT / "eval"
POOL_QIDS = [f"d{i:03d}" for i in range(1, 9)]   # d001-d008, satu contoh per kategori set A
EMB_PATH = EVAL / "dev_question_emb.npz"
INTRO = "Worked examples (question and a correct SQLite query). Follow their patterns, not their exact values:"


def _dev():
    return pd.read_csv(EVAL / "questions_dev.csv", dtype=str, keep_default_na=False).set_index("qid")


def examples(qids):
    """[(question, gold_sql)] for the given dev qids, in order."""
    dev = _dev()
    return [(dev.loc[q, "question"], " ".join(dev.loc[q, "gold_sql"].split())) for q in qids]


def format(pairs):
    """Render example pairs as a prompt block, or '' when there are none."""
    if not pairs:
        return ""
    blocks = [f"Q: {q}\nSQL: {sql}" for q, sql in pairs]
    return INTRO + "\n\n" + "\n\n".join(blocks)


def static():
    return examples(POOL_QIDS)


def _embeddings():
    z = np.load(EMB_PATH, allow_pickle=True)
    return list(z["questions"]), {q: v for q, v in zip(z["qids"], z["vecs"])}


def dynamic(question, k=3, pool_qids=POOL_QIDS):
    """The k pool examples most similar to `question`, the exact question excluded (leave-one-out on dev)."""
    cached_questions, by_qid = _embeddings()
    pool = [(q, by_qid[q]) for q in pool_qids]
    qv = _query_vector(question, cached_questions, by_qid)
    scored = sorted(((float(qv @ v), q) for q, v in pool if _dev().loc[q, "question"] != question), reverse=True)
    return examples([q for _, q in scored[:k]])


def _query_vector(question, cached_questions, by_qid):
    """The question's cached embedding (dev), or one encoded now (test, production) with bge-small."""
    qids = list(by_qid)
    for i, cq in enumerate(cached_questions):
        if cq == question:
            return by_qid[qids[i]]
    from sentence_transformers import SentenceTransformer     # only needed off the cached dev set
    return SentenceTransformer("BAAI/bge-small-en-v1.5").encode([question], normalize_embeddings=True)[0]
