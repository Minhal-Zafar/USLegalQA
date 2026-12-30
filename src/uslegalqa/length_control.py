"""How much of the fine-tuning gain is answer length?

Cuts each open-book (B2) prediction to the word count of the fine-tuned (F1)
prediction for the same item, rescores ROUGE-1, and reports the share of the
B2 -> F1 gap the cut closes, with an opinion-level bootstrap interval.

Usage:
    python -m uslegalqa.length_control
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from .evaluate import bootstrap_ci, item_key, load, resampled_means, rouge_scores


def truncate_to(text: str, n_words: int) -> str:
    return " ".join(text.split()[:n_words])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--open-book", default="data/predictions/b2.jsonl")
    ap.add_argument("--finetuned", nargs="+", default=[
        f"data/predictions/f1_seed{s}.jsonl" for s in (42, 1, 2)])
    ap.add_argument("--out", default="data/results/length_control.json")
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    b2 = load(Path(args.open_book))
    refs = [r["answer"] for r in b2]
    groups = np.array([r["cluster_id"] for r in b2])
    b2_r1 = rouge_scores(refs, [r["prediction"] for r in b2])["rouge1_f"]

    report = {"open_book": bootstrap_ci(b2_r1, groups, seed=args.seed)}
    for path in args.finetuned:
        f1 = load(Path(path))
        assert [item_key(r) for r in f1] == [item_key(r) for r in b2], "items not aligned"
        f1_r1 = rouge_scores(refs, [r["prediction"] for r in f1])["rouge1_f"]
        cut = [truncate_to(a["prediction"], len(b["prediction"].split())) for a, b in zip(b2, f1)]
        cut_r1 = rouge_scores(refs, cut)["rouge1_f"]

        # Share of the gap closed, bootstrapped by opinion as a ratio of means.
        rng = np.random.default_rng(args.seed)
        num = resampled_means(cut_r1 - b2_r1, groups, 2000, rng)
        rng = np.random.default_rng(args.seed)  # same resamples for the denominator
        den = resampled_means(f1_r1 - b2_r1, groups, 2000, rng)
        share = (cut_r1 - b2_r1).mean() / (f1_r1 - b2_r1).mean()
        report[Path(path).stem] = {
            "finetuned": bootstrap_ci(f1_r1, groups, seed=args.seed),
            "open_book_cut_to_finetuned_length": bootstrap_ci(cut_r1, groups, seed=args.seed),
            "share_of_gap_closed": round(float(share), 3),
            "share_ci95": [round(float(x), 3) for x in np.percentile(num / den, [2.5, 97.5])],
        }
        print(f"{Path(path).stem:<12} B2 {b2_r1.mean():.4f}  B2-cut {cut_r1.mean():.4f}  "
              f"F1 {f1_r1.mean():.4f}  gap closed {100 * share:.1f}% "
              f"{report[Path(path).stem]['share_ci95']}")

    Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    assert truncate_to("a b  c d", 2) == "a b"
    main()
