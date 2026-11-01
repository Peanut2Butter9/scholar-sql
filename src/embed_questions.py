"""Pre-compute bge-small embeddings of a question set for the dynamic few-shot (M3/M5).

ScholarSQL's venv has no torch, so dynamic few-shot reads these caches instead of encoding at run time
(src/fewshot.py). Run this with a venv that has sentence-transformers (ScholarRAG's), offline:

    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \\
        ~/Projects/scholar-rag/.venv/bin/python src/embed_questions.py eval/questions_dev.csv eval/dev_question_emb.npz
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \\
        ~/Projects/scholar-rag/.venv/bin/python src/embed_questions.py eval/questions_v1.csv eval/test_question_emb.npz

The .npz holds aligned arrays qids, questions, vecs (float32, L2-normalised). Question-to-question
similarity needs no prompt prefix, so none is added.
"""
import csv, sys

import numpy as np

MODEL = "BAAI/bge-small-en-v1.5"   # model yang sama seperti ScholarRAG


def encode(in_csv, out_npz, model_name=MODEL):
    from sentence_transformers import SentenceTransformer   # hanya ada di venv dengan torch
    rows = list(csv.DictReader(open(in_csv)))
    qids = [r["qid"] for r in rows]
    questions = [r["question"] for r in rows]
    vecs = SentenceTransformer(model_name).encode(questions, normalize_embeddings=True).astype("float32")
    np.savez(out_npz, qids=np.array(qids), questions=np.array(questions, dtype=object), vecs=vecs)
    return len(qids), vecs.shape


if __name__ == "__main__":
    n, shape = encode(sys.argv[1], sys.argv[2])
    print(f"wrote {sys.argv[2]}: {n} questions, vecs {shape}")
