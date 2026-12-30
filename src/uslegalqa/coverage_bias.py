"""Do the eligible SCDB cases missing from USLegalQA differ by year or topic?

Eligible = every SCDB case decided 2005-2023. Compares included and missing
cases by decision year and issue area with chi-square tests of independence.

Usage:
    python -m uslegalqa.coverage_bias --scdb SCDB_2025_01_caseCentered_Citation.csv
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from scipy.stats import chi2_contingency

from .scdb import ISSUE_AREAS
from .split import load_pairs


def eligible(path: Path, year_from: int, year_to: int) -> list[dict]:
    rows = []
    with path.open(encoding="latin-1", newline="") as f:
        for r in csv.DictReader(f):
            year = int(r["dateDecision"][-4:]) if r.get("dateDecision") else None
            if year and year_from <= year <= year_to:
                rows.append({"scdb_id": r["caseId"], "year": year,
                             "area": ISSUE_AREAS.get((r.get("issueArea") or "").strip(), "uncoded"),
                             "has_cite": bool((r.get("usCite") or "").strip())})
    return rows


def table(rows: list[dict], key: str, included: set[str]) -> dict:
    inc = Counter(r[key] for r in rows if r["scdb_id"] in included)
    mis = Counter(r[key] for r in rows if r["scdb_id"] not in included)
    groups = sorted(set(inc) | set(mis))
    chi2, p, dof, _ = chi2_contingency([[inc[g] for g in groups], [mis[g] for g in groups]])
    return {"groups": {str(g): {"included": inc[g], "missing": mis[g],
                                "missing_pct": round(100 * mis[g] / (inc[g] + mis[g]), 1)}
                       for g in groups},
            "chi2": round(float(chi2), 2), "dof": dof, "p_value": float(f"{p:.3g}")}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scdb", required=True)
    ap.add_argument("--corpus", default="data/cleaned/opinions_audited.jsonl")
    ap.add_argument("--out", default="data/results/coverage_bias.json")
    args = ap.parse_args()

    rows = eligible(Path(args.scdb), 2005, 2023)
    included = {r["scdb_id"] for r in load_pairs(Path(args.corpus))}
    missing = [r for r in rows if r["scdb_id"] not in included]
    report = {
        "eligible": len(rows), "included": len(rows) - len(missing), "missing": len(missing),
        "missing_without_us_cite": sum(not r["has_cite"] for r in missing),
        "by_year": table(rows, "year", included),
        "by_issue_area": table(rows, "area", included),
    }
    Path(args.out).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"eligible {report['eligible']}, included {report['included']}, missing "
          f"{report['missing']} ({100 * report['missing'] / report['eligible']:.1f}%), "
          f"of which {report['missing_without_us_cite']} lack a U.S. Reports citation")
    for k in ("by_year", "by_issue_area"):
        t = report[k]
        print(f"\n{k}: chi2={t['chi2']} dof={t['dof']} p={t['p_value']}")
        for g, v in t["groups"].items():
            print(f"  {g:<22}{v['included']:>5}{v['missing']:>5}{v['missing_pct']:>7}%")


if __name__ == "__main__":
    main()
