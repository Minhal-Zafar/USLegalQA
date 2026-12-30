"""Human annotation packs and inter-annotator agreement.

  relabel  Blind sheets for re-classifying the 178 rejected quotations. Raters
           see no suggested class, no author class and no notes; each rater
           gets the cases in a different random order.
  expert   A stratified sample of pairs for two legally trained annotators to
           rate for correctness, support and completeness.
  agree    Cohen's kappa between completed sheets (quadratic-weighted for the
           ordinal expert scales), plus raw agreement and disagreements.

Sheets are UTF-8 CSV with a byte-order mark, so Excel opens them correctly.

Usage:
    python -m uslegalqa.annotation relabel
    python -m uslegalqa.annotation expert --n 400
    python -m uslegalqa.annotation agree relabel
    python -m uslegalqa.annotation agree expert
"""

from __future__ import annotations

import argparse
import csv
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from sklearn.metrics import cohen_kappa_score

from .baselines import passage_for
from .verify_diagnostic import _pieces

RELABEL_DIR = Path("annotation/relabel")
EXPERT_DIR = Path("annotation/expert")
CLASSES = ["fabrication", "misquotation", "from_memory", "unmarked_omission",
           "citation_omitted", "page_furniture", "encoding_artefact"]
EXPERT_SCALES = ["correctness", "support", "completeness"]


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def read_csv(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def divergence(span: str, window: str) -> str:
    """Source text lying between the verbatim pieces of a quotation."""
    pieces, uncovered = _pieces(span, window)
    gaps = [window[a[1]:b[0]] for a, b in zip(pieces, pieces[1:]) if b[0] > a[1]]
    lines = [f"SOURCE GAP ({len(g)} ch): {g!r}" for g in gaps]
    if uncovered:
        lines.append(f"{uncovered} quoted characters not found in order in the source")
    return "\n".join(lines) or "(no gaps found)"


def relabel(args) -> None:
    cases = read_jsonl(Path(args.failures))
    rng = random.Random(args.seed)
    ids = rng.sample(range(1000, 10000), len(cases))  # opaque ids, not case numbers
    base, key = [], []
    for bid, c in zip(ids, cases):
        base.append({"blind_id": bid, "case_name": c["case_name"], "question": c["question"],
                     "quotation": c["span"], "where_it_diverges": divergence(c["span"], c["window"]),
                     "source_window": c["window"], "class": "", "note": ""})
        key.append({"blind_id": bid, "class": c["classification"],
                    "suggested_class": c["suggested"], "cluster_id": c["cluster_id"],
                    "chunk_index": c["chunk_index"]})
    for rater, seed in (("A", args.seed + 1), ("B", args.seed + 2)):
        rows = base[:]
        random.Random(seed).shuffle(rows)
        write_csv(RELABEL_DIR / f"rater_{rater}.csv", rows)
    # Not for raters: the author's labels and the AI suggestion, for comparison only.
    write_csv(RELABEL_DIR / "private" / "author_labels.csv", key)
    print(f"{len(cases)} cases -> {RELABEL_DIR}/rater_A.csv, rater_B.csv "
          f"(key in {RELABEL_DIR}/private/)")


def expert(args) -> None:
    pairs = read_jsonl(Path(args.dataset))
    opinions = {o["cluster_id"]: o for o in read_jsonl(Path(args.opinions))}
    rng = random.Random(args.seed)
    rng.shuffle(pairs)
    # At most one pair per opinion, question types in dataset proportions.
    share = Counter(p["question_type"] for p in pairs)
    quota = {t: round(args.n * k / len(pairs)) for t, k in share.items()}
    quota[share.most_common(1)[0][0]] += args.n - sum(quota.values())
    used, picked = set(), []
    for p in pairs:
        if p["cluster_id"] not in used and quota[p["question_type"]] > 0:
            picked.append(p)
            used.add(p["cluster_id"])
            quota[p["question_type"]] -= 1
    assert len(picked) == args.n, f"only {len(picked)} pairs could be drawn"
    rows = []
    for i, p in enumerate(picked, 1):
        rows.append({
            "item": i, "case_name": p["case_name"], "citation": p.get("citation", ""),
            "date_decided": p["date_filed"],
            "opinion_link": f"https://www.courtlistener.com/opinion/{p['cluster_id']}/x/",
            "question_type": p["question_type"], "question": p["question"], "answer": p["answer"],
            "supporting_span": p["supporting_span"],
            "context": passage_for(p, opinions[p["cluster_id"]]),
            **{s: "" for s in EXPERT_SCALES}, "question_problem": "", "note": ""})
    write_csv(EXPERT_DIR / "annotator_A.csv", rows)
    write_csv(EXPERT_DIR / "annotator_B.csv", rows)
    write_csv(EXPERT_DIR / "private" / "sample_key.csv",
              [{"item": r["item"], "cluster_id": p["cluster_id"], "span_start": p["span_start"],
                "number_check": p.get("number_check", ""), "split": split_of(p, args)}
               for r, p in zip(rows, picked)])
    print(f"{len(rows)} pairs from {len(used)} opinions -> {EXPERT_DIR}/annotator_A.csv, "
          f"annotator_B.csv; types {dict(Counter(p['question_type'] for p in picked))}")


def split_of(pair: dict, args) -> str:
    if not hasattr(args, "_split"):
        args._split = {}
        for name in ("train", "val", "test"):
            for r in read_jsonl(Path(args.splits) / f"{name}.jsonl"):
                args._split[r["cluster_id"]] = name
    return args._split.get(pair["cluster_id"], "")


def kappa(a: list[str], b: list[str], ordinal: bool) -> dict:
    if ordinal:
        a, b = [int(x) for x in a], [int(x) for x in b]
    agree = sum(x == y for x, y in zip(a, b)) / len(a)
    k = cohen_kappa_score(a, b, weights="quadratic" if ordinal else None)
    return {"n": len(a), "agreement": round(agree, 3), "kappa": round(float(k), 3)}


def compare(sheets: dict[str, list[dict]], id_col: str, cols: list[str], ordinal: bool) -> dict:
    names = list(sheets)
    by_id = {n: {r[id_col]: r for r in rows} for n, rows in sheets.items()}
    report = {}
    for i, x in enumerate(names):
        for y in names[i + 1:]:
            for c in cols:
                ids = [k for k in by_id[x] if by_id[x][k].get(c, "").strip()
                       and by_id[y].get(k, {}).get(c, "").strip()]
                if not ids:
                    continue
                a = [by_id[x][k][c].strip() for k in ids]
                b = [by_id[y][k][c].strip() for k in ids]
                r = kappa(a, b, ordinal)
                r["disagreements"] = [k for k, u, v in zip(ids, a, b) if u != v]
                report[f"{x} vs {y}: {c}"] = r
                print(f"{x:>8} vs {y:<8} {c:<13} n={r['n']:<4} agreement {r['agreement']:.3f}  "
                      f"kappa {r['kappa']:.3f}  ({len(r['disagreements'])} to adjudicate)")
    return report


def agree(args) -> None:
    if args.task == "relabel":
        sheets = {n: read_csv(RELABEL_DIR / f"rater_{n}.csv") for n in ("A", "B")}
        sheets["author"] = read_csv(RELABEL_DIR / "private" / "author_labels.csv")
        for n in ("A", "B"):
            bad = {r["class"] for r in sheets[n] if r["class"].strip()} - set(CLASSES)
            assert not bad, f"rater {n}: unknown classes {bad}"
        report = compare(sheets, "blind_id", ["class"], ordinal=False)
        for n in ("A", "B"):
            print(f"rater {n}: {dict(Counter(r['class'] for r in sheets[n] if r['class'].strip()))}")
    else:
        sheets = {n: read_csv(EXPERT_DIR / f"annotator_{n}.csv") for n in ("A", "B")}
        for n, rows in sheets.items():
            bad = {r[s] for r in rows for s in EXPERT_SCALES if r[s].strip()} - {"0", "1", "2"}
            assert not bad, f"annotator {n}: ratings must be 0, 1 or 2, found {bad}"
        report = compare(sheets, "item", EXPERT_SCALES, ordinal=True)
        for s in EXPERT_SCALES:
            both = [(a[s], b[s]) for a, b in zip(sheets["A"], sheets["B"]) if a[s] and b[s]]
            full = sum(x == y == "2" for x, y in both)
            print(f"{s:<13} both annotators gave 2 on {full}/{len(both)}")
    out = (RELABEL_DIR if args.task == "relabel" else EXPERT_DIR) / "private" / "agreement.json"
    out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"-> {out}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("relabel")
    r.add_argument("--failures", default="data/diagnostic/failures_for_review.jsonl")
    r.add_argument("--seed", type=int, default=2027)
    e = sub.add_parser("expert")
    e.add_argument("--dataset", default="data/dataset/uslegalqa_v3_audited.jsonl")
    e.add_argument("--opinions", default="data/cleaned/opinions_audited.jsonl")
    e.add_argument("--splits", default="data/dataset/splits")
    e.add_argument("--n", type=int, default=400)
    e.add_argument("--seed", type=int, default=2027)
    a = sub.add_parser("agree")
    a.add_argument("task", choices=["relabel", "expert"])
    args = ap.parse_args()
    {"relabel": relabel, "expert": expert, "agree": agree}[args.cmd](args)


if __name__ == "__main__":
    main()
