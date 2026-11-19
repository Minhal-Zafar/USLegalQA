"""Build the static data for the GitHub Pages explorer in docs/.

python docs/build_site_data.py   (from the repo root)

Writes docs/data/index.json (one light row per test pair) and
docs/data/op/<cluster_id>.json (opinion text + its pairs + model predictions),
so the page only downloads the opinion a visitor opens.
"""
import json, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "data"
SYSTEMS = {"b1": "b1.jsonl", "b2": "b2.jsonl", "f1": "f1_seed42.jsonl"}


def jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def utf16(text, i):
    # Python offsets are code points; JS string offsets are UTF-16 units.
    return len(text[:i].encode("utf-16-le")) // 2


def main():
    pairs = jsonl(ROOT / "data/dataset/splits/test.jsonl")
    ids = {p["cluster_id"] for p in pairs}
    opinions = {}
    with open(ROOT / "data/cleaned/opinions_audited.jsonl", encoding="utf-8") as f:
        for line in f:
            o = json.loads(line)
            if o["cluster_id"] in ids:
                opinions[o["cluster_id"]] = o

    preds = {}
    for sys, fn in SYSTEMS.items():
        rows = jsonl(ROOT / "data/predictions" / fn)
        assert len(rows) == len(pairs), (sys, len(rows))
        for i, (r, p) in enumerate(zip(rows, pairs)):
            assert (r["cluster_id"], r["question"]) == (p["cluster_id"], p["question"]), (sys, i)
            preds.setdefault(i, {})[sys] = r["prediction"]

    (OUT / "op").mkdir(parents=True, exist_ok=True)
    index, per_op = [], {}
    for i, p in enumerate(pairs):
        text = opinions[p["cluster_id"]]["text"]
        s, e = p["span_start"], p["span_end"]
        assert text[s:e] == p["supporting_span"], f"span mismatch at pair {i}"
        index.append([i, p["cluster_id"], p["case_name"], p["date_filed"][:4],
                      p["question_type"], p["category"], p["question"]])
        per_op.setdefault(p["cluster_id"], []).append({
            "i": i, "q": p["question"], "a": p["answer"], "type": p["question_type"],
            "pos": p["chunk_position"], "s": utf16(text, s), "e": utf16(text, e),
            "pred": preds[i],
        })

    for cid, plist in per_op.items():
        o = opinions[cid]
        (OUT / "op" / f"{cid}.json").write_text(json.dumps({
            "case": pairs[plist[0]["i"]]["case_name"],
            "citation": o.get("citation"), "date": o.get("date_filed"),
            "author": o.get("primary_author"), "text": o["text"], "pairs": plist,
        }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")),
                                    encoding="utf-8")

    # ring cards: short, verified quotes from different opinions
    cards, seen = [], set()
    for i, p in enumerate(pairs):
        span = p["supporting_span"]
        if p["cluster_id"] in seen or not (90 <= len(span) <= 210) or p["question_type"] not in ("holding", "legal_principle"):
            continue
        seen.add(p["cluster_id"])
        cards.append({"i": i, "case": p["case_name"], "cite": p.get("citation"), "year": p["date_filed"][:4],
                      "cat": p["category"], "quote": span})
    step = max(1, len(cards) // 16)
    cards = cards[::step][:16]

    # coverage across the whole released dataset
    rep = json.load(open(ROOT / "data/dataset/splits/split_report.json", encoding="utf-8"))
    cov = {"types": {}, "cats": {}}
    for s in rep["splits"]:
        for k, v in s["question_types"].items():
            cov["types"][k] = cov["types"].get(k, 0) + v
        for k, v in s["categories"].items():
            cov["cats"][k] = cov["cats"].get(k, 0) + v

    extra = {"cards": cards, "coverage": cov, "examples": failure_examples()}
    (OUT / "extra.json").write_text(json.dumps(extra, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"{len(index)} pairs, {len(per_op)} opinions, all spans verified; {len(cards)} cards, "
          f"{len(extra['examples'])} failure examples")


def failure_examples():
    """One hand-classified verification failure per class, as word-level diff segments against the source."""
    import csv
    diag = ROOT / "data/diagnostic"
    fails = jsonl(diag / "failures_for_review.jsonl")
    rows = list(csv.DictReader(open(diag / "author_review.csv", encoding="utf-8"))) + \
        list(csv.DictReader(open(diag / "author_review_155.csv", encoding="utf-8")))
    by_class = {}
    for r in rows:
        f = fails[int(r["case"])]
        assert f["case_name"] == r["case_name"], r["case"]  # review rows index the failures file
        by_class.setdefault(r["author_class"], []).append(f)
    junk = re.compile(r"[\x80-\x9f�]")

    def pick_score(f, segs):
        # readable first: no mojibake outside the encoding class, a visible header for page furniture, then short
        diff_src = " ".join(t for s, t in segs if s == "source")
        cls = f["_cls"]
        bad = 0 if cls == "encoding_artefact" else len(junk.findall(" ".join(t for _, t in segs)))
        need = cls == "page_furniture" and "Cite as" not in diff_src
        return (need, bad, len(f["span"]))

    out = {}
    for cls, fs in by_class.items():
        best = None
        for f in fs:
            f["_cls"] = cls
            segs = diff_segments(f["span"], f["window"])
            key = pick_score(f, segs)
            if best is None or key < best[0]:
                best = (key, f, segs)
        _, f, segs = best
        if cls != "encoding_artefact":  # mangled footnote markers in the source text; show them as a neutral mark
            segs = [[s, junk.sub("▯", re.sub(f"(?:{junk.pattern})+", "▯", t))] for s, t in segs]
        out[cls] ={"case": f["case_name"], "question": f["question"], "segs": segs, "count": len(fs)}
    return out


def diff_segments(span, window):
    """Word-level diff of an AI quotation against its source window: same / source-only / quote-only runs."""
    import difflib
    q, src = span.split(), window.split()
    # compare letters/digits only, so curly vs straight quotes and encoding junk don't count as differences
    norm = lambda ws: [re.sub(r"[^a-z0-9§]", "", w.lower()) for w in ws]
    nq, ns = norm(q), norm(src)
    sm = difflib.SequenceMatcher(None, nq, ns, autojunk=False)
    blocks = [b for b in sm.get_matching_blocks() if b.size >= 3] or [b for b in sm.get_matching_blocks() if b.size]
    lo, hi = blocks[0].b - blocks[0].a, blocks[-1].b + blocks[-1].size + (len(q) - blocks[-1].a - blocks[-1].size)
    lo, hi = max(0, lo), min(len(src), hi)
    sm = difflib.SequenceMatcher(None, nq, ns[lo:hi], autojunk=False)
    segs = []
    for op, a1, a2, b1, b2 in sm.get_opcodes():
        if op == "equal":
            t = q[a1:a2]
            segs.append(["same", " ".join(t if len(t) <= 26 else t[:12] + ["…"] + t[-12:])])
        else:
            if b2 > b1:
                t = src[lo + b1:lo + b2]
                segs.append(["source", " ".join(t if len(t) <= 30 else t[:14] + ["…"] + t[-14:])])
            if a2 > a1:
                segs.append(["quote", " ".join(q[a1:a2])])
    return segs


if __name__ == "__main__":
    main()
