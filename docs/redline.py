"""Apply an edit list to a .docx as Word tracked changes.

Edits are addressed by paragraph index: the position of the <w:p> in document
order (table cells included), as printed by `--dump`. All indices refer to
the ORIGINAL document; inserted paragraphs do not shift them.

Edit module (a .py file) defines any of:
    REPLACE = {idx: "new paragraph text"}           whole-paragraph rewrite
    SUB = [(idx, "old substring", "new substring")] in-paragraph change
    INSERT_AFTER = [(idx, "text", style_idx)]       new paragraph after idx,
                                                    formatted like style_idx
    ROW_AFTER = [(idx, ["cell", ...])]              new table row after the
                                                    row containing paragraph idx

Usage:
    python docs/redline.py --dump in.docx > paras.txt
    python docs/redline.py in.docx docs/m598_edits.py out.docx --author Claude
"""

from __future__ import annotations

import argparse
import copy
import importlib.util
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from lxml import etree

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
q = lambda tag: f"{{{W}}}{tag}"


class Redliner:
    def __init__(self, root, author: str):
        self.root = root
        self.author = author
        self.date = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.next_id = 90000
        self.paras = list(root.iter(q("p")))

    def _mark(self, tag: str):
        el = etree.Element(q(tag))
        el.set(q("id"), str(self.next_id))
        el.set(q("author"), self.author)
        el.set(q("date"), self.date)
        self.next_id += 1
        return el

    @staticmethod
    def text_runs(p):
        """Runs carrying text, in order, including those inside hyperlinks."""
        return [r for r in p.iter(q("r"))
                if r.find(q("t")) is not None and r.getparent().tag != q("del")]

    @staticmethod
    def text(p) -> str:
        return "".join(t.text or "" for r in Redliner.text_runs(p) for t in r.iter(q("t")))

    def _new_run(self, text: str, like=None):
        r = etree.Element(q("r"))
        if like is not None and like.find(q("rPr")) is not None:
            r.append(copy.deepcopy(like.find(q("rPr"))))
        t = etree.SubElement(r, q("t"))
        t.text = text
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        return r

    def _delete_run(self, r):
        for t in r.findall(q("t")):
            t.tag = q("delText")
        d = self._mark("del")
        r.addprevious(d)
        d.append(r)
        return d

    def _split_run(self, r, at: int):
        """Split a single-<w:t> run at character offset `at`; return (left, right)."""
        ts = r.findall(q("t"))
        assert len(ts) == 1, "run with several text nodes"
        s = ts[0].text or ""
        right = copy.deepcopy(r)
        ts[0].text = s[:at]
        right.find(q("t")).text = s[at:]
        for t in (ts[0], right.find(q("t"))):
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        r.addnext(right)
        return r, right

    def replace(self, idx: int, new: str):
        p = self.paras[idx]
        runs = self.text_runs(p)
        assert runs, f"paragraph {idx} has no text"
        like = runs[0]
        last = None
        for r in runs:
            last = self._delete_run(r)
        ins = self._mark("ins")
        ins.append(self._new_run(new, like))
        last.addnext(ins)

    def sub(self, idx: int, old: str, new: str):
        p = self.paras[idx]
        full = self.text(p)
        assert full.count(old) == 1, f"paragraph {idx}: {old!r} found {full.count(old)} times"
        start = full.index(old)
        end = start + len(old)
        # Split runs so that [start, end) falls on run boundaries.
        pos = 0
        for r in self.text_runs(p):
            n = len(r.find(q("t")).text or "")
            for cut in (start, end):
                if pos < cut < pos + n:
                    r, _ = self._split_run(r, cut - pos)
                    n = cut - pos
            pos += n
        pos, covered = 0, []
        for r in self.text_runs(p):
            n = len(r.find(q("t")).text or "")
            if start <= pos and pos + n <= end and n:
                covered.append(r)
            pos += n
        ins = self._mark("ins")
        if covered:
            ins.append(self._new_run(new, covered[0]))
            last = None
            for r in covered:
                last = self._delete_run(r)
            last.addnext(ins)
        else:  # pure insertion at a boundary
            anchor = next(r for r in self.text_runs(p))
            ins.append(self._new_run(new, anchor))
            pos = 0
            for r in self.text_runs(p):
                n = len(r.find(q("t")).text or "")
                if pos + n == start:
                    r.addnext(ins)
                    break
                pos += n
            else:
                raise AssertionError(f"paragraph {idx}: no boundary at {start}")
        if new == "":
            ins.getparent().remove(ins)

    def insert_after(self, idx: int, text: str, style_idx: int, after=None):
        src = self.paras[style_idx]
        p = etree.Element(q("p"))
        if src.find(q("pPr")) is not None:
            ppr = copy.deepcopy(src.find(q("pPr")))
            for sect in ppr.findall(q("sectPr")):
                ppr.remove(sect)
            p.append(ppr)
        else:
            ppr = etree.SubElement(p, q("pPr"))
        rpr = ppr.find(q("rPr"))
        if rpr is None:
            rpr = etree.SubElement(ppr, q("rPr"))
        rpr.insert(0, self._mark("ins"))  # the paragraph mark itself is inserted
        ins = self._mark("ins")
        runs = self.text_runs(src)
        ins.append(self._new_run(text, runs[0] if runs else None))
        p.append(ins)
        (after if after is not None else self.paras[idx]).addnext(p)
        return p

    def row_after(self, idx: int, cells: list[str]):
        tr = next(a for a in self.paras[idx].iterancestors(q("tr")))
        new = copy.deepcopy(tr)
        trpr = new.find(q("trPr"))
        if trpr is None:
            trpr = etree.Element(q("trPr"))
            new.insert(0 if new.find(q("tblPrEx")) is None else 1, trpr)
        trpr.append(self._mark("ins"))
        tcs = new.findall(q("tc"))
        assert len(tcs) == len(cells), f"row has {len(tcs)} cells, got {len(cells)}"
        for tc, text in zip(tcs, cells):
            ps = tc.findall(q("p"))
            for extra in ps[1:]:
                tc.remove(extra)
            p = ps[0]
            runs = self.text_runs(p)
            like = copy.deepcopy(runs[0]) if runs else None
            for child in list(p):
                if child.tag != q("pPr"):
                    p.remove(child)
            ins = self._mark("ins")
            ins.append(self._new_run(text, like))
            p.append(ins)
        tr.addnext(new)


def resize_images(root, src: str, images: dict[str, bytes]) -> None:
    """Keep each replaced image's width in the document; set height to its new aspect ratio.

    Image swaps cannot be tracked in Word; the edit list marks them by a tracked caption change.
    """
    import io
    from PIL import Image
    R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    A = "http://schemas.openxmlformats.org/drawingml/2006/main"
    WP = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
    with zipfile.ZipFile(src) as z:
        rels = etree.fromstring(z.read("word/_rels/document.xml.rels"))
    target = {r.get("Id"): "word/" + r.get("Target") for r in rels}
    for blip in root.iter(f"{{{A}}}blip"):
        name = target.get(blip.get(f"{{{R}}}embed"))
        if name not in images:
            continue
        w, h = Image.open(io.BytesIO(images[name])).size
        drawing = next(blip.iterancestors(q("drawing")))
        for ext in list(drawing.iter(f"{{{WP}}}extent")) + list(drawing.iter(f"{{{A}}}ext")):
            if ext.get("cx"):
                ext.set("cy", str(round(int(ext.get("cx")) * h / w)))


def load_edits(path: Path):
    spec = importlib.util.spec_from_file_location("edits", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("edits", nargs="?")
    ap.add_argument("dst", nargs="?")
    ap.add_argument("--author", default="Claude")
    ap.add_argument("--dump", action="store_true")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    with zipfile.ZipFile(args.src) as z:
        xml = z.read("word/document.xml")
    root = etree.fromstring(xml)
    rl = Redliner(root, args.author)

    if args.dump:
        for i, p in enumerate(rl.paras):
            if rl.text(p).strip():
                print(f"[{i}] {rl.text(p)}")
        return

    ed = load_edits(Path(args.edits))
    for idx, old, new in getattr(ed, "SUB", []):
        rl.sub(idx, old, new)
    for idx, new in getattr(ed, "REPLACE", {}).items():
        rl.replace(idx, new)
    for idx, cells in getattr(ed, "ROW_AFTER", []):
        rl.row_after(idx, cells)
    last_inserted: dict[int, object] = {}
    for idx, text, style_idx in getattr(ed, "INSERT_AFTER", []):
        last_inserted[idx] = rl.insert_after(idx, text, style_idx, last_inserted.get(idx))

    images = {k: Path(v).read_bytes() for k, v in getattr(ed, "IMAGES", {}).items()}
    if images:
        resize_images(root, args.src, images)

    out_xml = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    tmp = Path(tempfile.mkdtemp()) / "out.docx"
    with zipfile.ZipFile(args.src) as zin, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            if item.filename.endswith("/"):
                continue
            data = out_xml if item.filename == "word/document.xml" else \
                images.get(item.filename) or zin.read(item.filename)
            zout.writestr(item, data)
    shutil.move(str(tmp), args.dst)
    print(f"{len(getattr(ed, 'REPLACE', {}))} rewrites, {len(getattr(ed, 'SUB', []))} "
          f"substitutions, {len(getattr(ed, 'INSERT_AFTER', []))} new paragraphs, "
          f"{len(getattr(ed, 'ROW_AFTER', []))} new rows -> {args.dst}")


if __name__ == "__main__":
    main()
