"""Controlled train-test leakage experiment.

The questions from each test opinion are split in half. The probe half is
the evaluation set. The other half is moved into a copy of the training
set, replacing the same number of random training pairs so the training size
is unchanged. Two models are then compared on the probe half:

  clean  the ordinary F1 model, which has seen no test opinion
  leaky  F1 trained on train_leaky.jsonl, which has seen sibling questions
         from every test opinion

The score difference is how far question-level splitting inflates results.

Usage:
    python -m uslegalqa.leakage_split build
    python -m uslegalqa.leakage_split subset data/predictions/f1_seed42.jsonl data/predictions/f1_seed42_probe.jsonl
"""

from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from pathlib import Path

from .evaluate import item_key

OUT = Path("data/dataset/splits_leakage")


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def build(train: list[dict], test: list[dict], seed: int) -> tuple[list, list]:
    rng = random.Random(seed)
    by_op = defaultdict(list)
    for p in test:
        by_op[p["cluster_id"]].append(p)
    probe, leak = [], []
    for op in sorted(by_op):
        qs = by_op[op][:]
        rng.shuffle(qs)
        half = len(qs) // 2
        leak += qs[:half]
        probe += qs[half:]  # odd counts give the extra question to the probe
    keep = rng.sample(train, len(train) - len(leak))
    leaky = keep + leak
    rng.shuffle(leaky)
    return leaky, probe


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--splits", default="data/dataset/splits")
    b.add_argument("--seed", type=int, default=2027)
    s = sub.add_parser("subset", help="Keep only probe items, in probe order.")
    s.add_argument("preds")
    s.add_argument("out")
    args = ap.parse_args()

    if args.cmd == "build":
        train = read_jsonl(Path(args.splits) / "train.jsonl")
        test = read_jsonl(Path(args.splits) / "test.jsonl")
        leaky, probe = build(train, test, args.seed)
        write_jsonl(OUT / "train_leaky.jsonl", leaky)
        write_jsonl(OUT / "test_probe.jsonl", probe)
        test_ops = {p["cluster_id"] for p in test}
        seen = sum(p["cluster_id"] in test_ops for p in leaky)
        print(f"train_leaky {len(leaky)} pairs ({seen} from test opinions); "
              f"test_probe {len(probe)} pairs / {len({p['cluster_id'] for p in probe})} opinions -> {OUT}")
    else:
        probe = read_jsonl(OUT / "test_probe.jsonl")
        preds = {item_key(r): r for r in read_jsonl(Path(args.preds))}
        # Prediction files carry no span offsets, so match on the item key fields.
        rows = [preds[item_key(p)] for p in probe]
        write_jsonl(Path(args.out), rows)
        print(f"{len(rows)} probe predictions -> {args.out}")


if __name__ == "__main__":
    tr = [{"cluster_id": i, "question": str(i)} for i in range(20)]
    te = [{"cluster_id": 100 + i // 3, "question": f"t{i}"} for i in range(9)]
    lk, pr = build(tr, te, 0)
    assert len(lk) == 20 and len(pr) == 6 and not {p["question"] for p in pr} & {p["question"] for p in lk}
    main()
