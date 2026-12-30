"""Flag answers containing a number that their supporting span does not contain.

Adds two fields to every pair:
    number_check          "ok"          every number in the answer is in the span
                          "in_opinion"  some are not in the span, but all occur
                                        elsewhere in the opinion
                          "absent"      some occur nowhere in the opinion
    numbers_not_in_span   the numbers that are not in the span

Flagged pairs are kept; the flag lets users filter them. Only digit numbers are
checked ("1983", "5-4", "$400 million" -> 400); spelled-out numbers are not.

Usage:
    python -m uslegalqa.flag_numbers
"""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path

from .split import load_pairs

CORPUS = Path("data/cleaned/opinions_audited.jsonl")
DATASET = Path("data/dataset/uslegalqa_v3_audited.jsonl")
SPLITS = Path("data/dataset/splits")

_NUM = re.compile(r"\d+(?:[.,]\d+)*")


def numbers(text: str) -> set[str]:
    # "1,234" and "1234" are the same number; strip thousands separators.
    return {m.group().replace(",", "") for m in _NUM.finditer(text)}


def check(pair: dict, opinion_numbers: set[str]) -> tuple[str, list[str]]:
    missing = sorted(numbers(pair["answer"]) - numbers(pair["supporting_span"]))
    if not missing:
        return "ok", []
    return ("in_opinion" if set(missing) <= opinion_numbers else "absent"), missing


def annotate(pairs: list[dict], opinion_numbers: dict[int, set[str]]) -> Counter:
    counts = Counter()
    for p in pairs:
        p["number_check"], p["numbers_not_in_span"] = check(p, opinion_numbers[p["cluster_id"]])
        counts[p["number_check"]] += 1
    return counts


def main() -> None:
    opinion_numbers = {r["cluster_id"]: numbers(r["text"]) for r in load_pairs(CORPUS)}
    for path in [DATASET] + [SPLITS / f"{s}.jsonl" for s in ("train", "val", "test")]:
        pairs = load_pairs(path)
        counts = annotate(pairs, opinion_numbers)
        path.write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in pairs),
                        encoding="utf-8")
        print(f"{path.name:<28}{len(pairs):>7} pairs  {dict(counts)}")


if __name__ == "__main__":
    assert numbers("$1,234 in 2005; 5-4 vote; 3.5%") == {"1234", "2005", "5", "4", "3.5"}
    assert check({"answer": "decided 5-4 in 2008", "supporting_span": "a 5-4 vote"},
                 {"2008"}) == ("in_opinion", ["2008"])
    main()
