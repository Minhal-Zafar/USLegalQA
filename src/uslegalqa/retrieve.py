"""A real retriever in place of the gold-centred passage.

BM25 over fixed windows cut from every released opinion. The query is the
case name plus the question, which is what the open-book prompt already
reveals. The top window replaces the gold-centred passage, at about the same
length, so B2 and F1 can be rerun on retrieved rather than oracle context.

Reports retrieval quality on the test split:
  opinion@k  the right opinion is among the top k windows
  span@k     a top-k window overlaps the gold supporting span

Usage:
    python -m uslegalqa.retrieve
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import CountVectorizer

from .prepare_kaggle import kaggle_record


def windows(text: str, size: int, stride: int) -> list[tuple[int, int]]:
    starts = range(0, max(1, len(text) - size + stride), stride)
    return [(s, min(len(text), s + size)) for s in starts]


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.2, b: float = 0.75):
        self.vec = CountVectorizer(lowercase=True, stop_words="english",
                                   token_pattern=r"(?u)\b\w\w+\b")
        tf = self.vec.fit_transform(docs).tocsc().astype(np.float32)
        n = tf.shape[0]
        df = np.diff(tf.indptr)
        idf = np.log1p((n - df + 0.5) / (df + 0.5)).astype(np.float32)
        dl = np.asarray(tf.sum(axis=1)).ravel()
        norm = k1 * (1 - b + b * dl / dl.mean())
        tf = tf.tocoo()
        w = tf.data * (k1 + 1) / (tf.data + norm[tf.row]) * idf[tf.col]
        from scipy.sparse import csr_matrix
        self.w = csr_matrix((w, (tf.row, tf.col)), shape=tf.shape).T.tocsr()  # terms x docs

    def top(self, queries: list[str], k: int) -> np.ndarray:
        q = self.vec.transform(queries)
        q.data[:] = 1  # each query term counts once
        scores = (q @ self.w).toarray()
        return np.argsort(-scores, axis=1)[:, :k]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--opinions", default="data/cleaned/opinions_audited.jsonl")
    ap.add_argument("--test", default="data/dataset/splits/test.jsonl")
    ap.add_argument("--out", default="data/kaggle_upload/test_with_retrieved.jsonl")
    ap.add_argument("--report", default="data/results/retrieval.json")
    ap.add_argument("--size", type=int, default=2400, help="Window characters (gold passages average about this).")
    ap.add_argument("--stride", type=int, default=1200)
    args = ap.parse_args()

    read = lambda p: [json.loads(l) for l in Path(p).read_text(encoding="utf-8").splitlines() if l.strip()]
    opinions = {o["cluster_id"]: o for o in read(args.opinions)}
    test = read(args.test)

    meta, docs = [], []
    for cid, o in opinions.items():
        for s, e in windows(o["text"], args.size, args.stride):
            meta.append((cid, s, e))
            docs.append(o["text"][s:e])
    bm = BM25(docs)
    top = bm.top([f"{p['case_name']} {p['question']}" for p in test], k=5)

    hits = {f"{m}@{k}": 0 for m in ("opinion", "span") for k in (1, 5)}
    with Path(args.out).open("w", encoding="utf-8") as f:
        for p, row in zip(test, top):
            got = [meta[i] for i in row]
            for k in (1, 5):
                hits[f"opinion@{k}"] += any(c == p["cluster_id"] for c, _, _ in got[:k])
                hits[f"span@{k}"] += any(c == p["cluster_id"] and s < p["span_end"] and p["span_start"] < e
                                         for c, s, e in got[:k])
            c, s, e = got[0]
            rec = kaggle_record(p, opinions[p["cluster_id"]], opinions[c]["text"][s:e])
            rec["retrieved_from"] = [c, s, e]
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    report = {"windows": len(docs), "size": args.size, "stride": args.stride, "n": len(test),
              **{k: round(v / len(test), 4) for k, v in hits.items()}}
    Path(args.report).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2), f"\n-> {args.out}")


if __name__ == "__main__":
    assert windows("abcdefghij", 4, 2) == [(0, 4), (2, 6), (4, 8), (6, 10)]
    _b = BM25(["the court held the statute void", "a contract dispute about cattle"])
    assert _b.top(["statute void"], 1)[0][0] == 0
    main()
