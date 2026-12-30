"""Cut separate writings that audit_corpus.py missed (supervisor review, Dec 2026).

first_separate_boundary() misses headings that wrap over several lines
("with whom ... join, concurring in part ...") or use mixed case
("Justice GINSBURG"). A corpus-wide scan for such headings found five opinions
still carrying a concurrence or dissent; the other hits were narrative
references to lower-court dissents. Each is cut at the heading, backed up over
its caption block, and pairs whose span ends past the cut are dropped. Earlier
offsets are unchanged, so every kept span still slices exactly.

Usage:
    python -m uslegalqa.trim_missed_writings
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from .segment import _RUNNING_HEADER_RE
from .split import describe, load_pairs, measure_leakage

# cluster_id -> opening words of the first missed separate writing
MISSED = {
    145782: "JUSTICE GINSBURG, with whom JUSTICE STEVENS,",       # Plains Commerce Bank
    145922: "Justice GINSBURG, with whom Justice STEVENS,",       # Herring
    809122: "JUSTICE GINSBURG, with whom JUSTICE SOTOMAYOR",      # NFIB v. Sebelius
    3214884: "JUSTICE GINSBURG, with whom JUSTICE BREYER and",    # RJR Nabisco
    4896549: "JUSTICE THOMAS, concurring in Parts",               # Americans for Prosperity
}

CORPUS = Path("data/cleaned/opinions_audited.jsonl")
DATASET = Path("data/dataset/uslegalqa_v3_audited.jsonl")
SPLITS = Path("data/dataset/splits")
TRIM_REPORT = Path("data/dataset/trimmed_opinions.json")


def cut_point(text: str, anchor: str) -> int:
    offset = text.index(anchor)
    # Back up to the caption block ("SUPREME COURT OF THE UNITED STATES" / page header).
    window_start = max(0, offset - 2500)
    window = text[window_start:offset]
    marks = [window.rfind("SUPREME COURT OF THE UNITED STATES")]
    marks += [m.start() for m in _RUNNING_HEADER_RE.finditer(window)]
    marks = [m for m in marks if m >= 0]
    return window_start + min(marks) if marks else offset


def write_jsonl(path: Path, recs: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs),
                    encoding="utf-8")


def main() -> None:
    corpus = load_pairs(CORPUS)
    cuts: dict[int, int] = {}
    trim_report = json.loads(TRIM_REPORT.read_text(encoding="utf-8"))
    for rec in corpus:
        cid = rec["cluster_id"]
        if cid not in MISSED:
            continue
        cut = cut_point(rec["text"], MISSED[cid])
        cuts[cid] = cut
        trim_report[str(cid)] = {
            "case_name": rec["case_name"], "cut_at": cut,
            "words_removed": len(rec["text"][cut:].split()),
            "words_kept": len(rec["text"][:cut].split()),
            "pass": "trim_missed_writings (supervisor review)"}
        rec["text"] = rec["text"][:cut].rstrip()
        rec["word_count"] = len(rec["text"].split())
    assert set(cuts) == set(MISSED), f"opinions not found: {set(MISSED) - set(cuts)}"

    pairs = load_pairs(DATASET)
    removed = Counter(p["cluster_id"] for p in pairs
                      if p["cluster_id"] in cuts and p["span_end"] > cuts[p["cluster_id"]])
    kept = [p for p in pairs
            if not (p["cluster_id"] in cuts and p["span_end"] > cuts[p["cluster_id"]])]
    for cid, n in removed.items():
        trim_report[str(cid)]["pairs_removed"] = n

    write_jsonl(CORPUS, corpus)
    write_jsonl(DATASET, kept)
    TRIM_REPORT.write_text(json.dumps(trim_report, indent=2), encoding="utf-8")

    # Re-filter the splits; no opinion moves between them.
    keep_keys = {(p["cluster_id"], p["question"]) for p in kept}
    report = json.loads((SPLITS / "split_report.json").read_text(encoding="utf-8"))
    described = []
    for name in ("train", "val", "test"):
        recs = [p for p in load_pairs(SPLITS / f"{name}.jsonl")
                if (p["cluster_id"], p["question"]) in keep_keys]
        write_jsonl(SPLITS / f"{name}.jsonl", recs)
        described.append(describe(name, recs, {p["cluster_id"] for p in recs}))
    report["splits"] = described
    report["leakage"] = measure_leakage(kept, tuple(report["ratios"]), report["seed"])
    (SPLITS / "split_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    for cid, n in removed.items():
        print(f"  {trim_report[str(cid)]['case_name'][:50]:<52}cut at {cuts[cid]:>7}  "
              f"-{trim_report[str(cid)]['words_removed']:>6} words  -{n:>3} pairs")
    print(f"Removed {sum(removed.values())} pairs; dataset now {len(kept)} pairs, "
          f"{len({p['cluster_id'] for p in kept})} opinions")
    print("splits:", {d["split"]: (d["pairs"], d["opinions"]) for d in described})


if __name__ == "__main__":
    main()
