#!/usr/bin/env python3
"""
extract_text.py — cheap multi-format text extraction for doc-distiller.

Pulls plain text out of source documents so Claude can read a few KB of text
instead of loading whole binaries into context. Everything runs locally: no
file is sent to an OCR or conversion service.

Usage:
    python extract_text.py <file-or-folder> --out <work-dir>
                           [--render-scanned] [--render-figures]
                           [--render-pages 3,7-9] [--dpi 110] [--max-side 2000]
                           [--pdf-engine auto|pymupdf|poppler]

Requires Python 3.9+. Libraries are optional and per format (see
requirements.txt next to this file); a missing one yields status "error" for
that file only, with the pip hint, and the run continues.

For each input it writes <work-dir>/<name>.txt, where <name> is the path
relative to the folder you passed, with "/" turned into "__" and the extension
kept (backend/spec.pdf -> backend__spec.pdf.txt), so two sources never share an
output. It prints one JSON line per file and keeps <work-dir>/_manifest.json,
which coverage_check.py reads.

status values:
    text          all content came out as text; use the .txt
    text+figures  text came out, but some content is visual: "figure_pages"
                  (PDF) or "figures" (DOCX) say where. Read those visually.
    partial       some pages have no text layer ("scanned_pages")
    scanned       no text layer at all; read the pages visually
    image         a standalone image; "read" is the file to open (BMP/TIFF are
                  converted to PNG first, one PNG per TIFF page)
    unsupported   format not handled; convert it first
    error         see "message"

What it does NOT do (so do not assume it): no OCR; DOCX has no page numbers and
auto-numbering ("1.2") is not stored as text; DOCX charts/SmartArt cannot be
exported as images; .xls gives values only (no formulas); the figure detector is
a heuristic that can miss a small diagram or flag a decorated page.

Exit code: 0 all files processed, 1 at least one "error", 2 nothing to process.

Map of this file (search for the banner comment):
    Tunable heuristics   thresholds of the scanned-page and figure detectors
    PDF                  PyMuPDF path, figure detection, page rendering, poppler fallback
    DOCX                 document-order walker, notes, headers, figures, legacy .doc
    EXCEL                formulas + cached values, legacy .xls
    TEXT / IMAGE         plain text files, BMP/TIFF conversion
    DISPATCH             per-extension routing, folder walk and skips, manifest, main()
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from collections import Counter

TEXT_EXTS = {".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".html", ".htm",
             ".yml", ".yaml", ".rst"}
READABLE_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
CONVERT_IMAGE_EXTS = {".bmp", ".tif", ".tiff"}
EXCEL_EXTS = {".xlsx", ".xlsm"}

# --- Tunable heuristics -------------------------------------------------------
# A real text page averages well over this many characters.
SCANNED_CHAR_PER_PAGE = 50
# Raster images smaller than this share of the page (or thinner than this many
# points) are icons, bullets or logos, not figures.
IMG_MIN_AREA_RATIO = 0.02
IMG_MIN_SIDE_PT = 36
# The same image on at least half of the pages (and 3+ pages) is page
# decoration: letterhead, watermark, slide background.
IMG_REPEAT_MIN_PAGES = 3
IMG_REPEAT_RATIO = 0.5
# A cluster of vector drawings counts as a diagram when it is at least this big
# and made of at least this many segments (a lone box or a rule is not one).
CLUSTER_MIN_SIDE_PT = 40
CLUSTER_MIN_AREA_RATIO = 0.01
CLUSTER_MIN_ITEMS = 5
FRAME_AREA_RATIO = 0.85          # a page-sized cluster with few items is a border
# Old PyMuPDF without cluster_drawings(): fall back to counting paths.
DRAW_PATHS_FIGURE = 40
# DOCX pictures smaller than this (both sides, inches) are icons.
DOCX_ICON_INCH = 0.6

MARKER = ".doc-distiller-work"
MANIFEST = "_manifest.json"
SKIP_DIR_NAMES = {"_obsoleti", "_obsolete", ".git", "node_modules", "__pycache__",
                  ".venv", "venv"}
SKIP_FILE_NAMES = {"thumbs.db", ".ds_store", "desktop.ini"}
INDEX_RE = re.compile(r"^00_(INDICE|INDEX)\b.*\.(txt|md)$", re.I)


def show(path):
    """Path as printed in the report: relative to the current folder when it is
    below it (shorter to read), absolute otherwise."""
    try:
        rel = os.path.relpath(path)
    except ValueError:                      # other drive
        return path
    return path if rel.startswith("..") else rel


def report(d):
    d = dict(d)
    for key in ("file", "out", "rendered_dir", "read", "skipped_dir"):
        if isinstance(d.get(key), str):
            d[key] = show(d[key])
    print(json.dumps(d, ensure_ascii=False), flush=True)


def write_out(out_dir, name, text):
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, name + ".txt")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def out_name_for(rel):
    """backend/spec.pdf -> backend__spec.pdf (the extension stays: spec.pdf and
    spec.docx must not land on the same output)."""
    rel = rel.replace("\\", "/").strip("/")
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    return re.sub(r'[<>:"|?*]', "_", "__".join(parts))


def parse_pages(spec):
    pages = set()
    for chunk in (spec or "").split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        if "-" in chunk:
            a, b = chunk.split("-", 1)
            pages.update(range(int(a), int(b) + 1))
        else:
            pages.add(int(chunk))
    return pages


# ------------------------------------------------------------------ PDF ------

def _pymupdf():
    try:
        import pymupdf          # current name
        return pymupdf
    except ImportError:
        try:
            import fitz         # name used before PyMuPDF 1.24.3
            return fitz
        except ImportError:
            return None


def _area(rect):
    return max(0.0, rect[2] - rect[0]) * max(0.0, rect[3] - rect[1])


def _overlap(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def _image_key(info):
    xref = info.get("xref") or 0
    if xref:
        return ("x", xref)
    return ("i", info.get("width"), info.get("height"), info.get("size"))


def _page_images(page):
    try:
        return page.get_image_info(xrefs=True)
    except Exception:
        return []


def _segments(drawing):
    """Straight axis-aligned segments of a drawing path: (x0, y0, x1, y1)."""
    segs, other = [], 0
    for item in drawing.get("items") or []:
        kind = item[0]
        if kind == "l":
            a, b = item[1], item[2]
            if abs(a.x - b.x) < 0.5 or abs(a.y - b.y) < 0.5:
                segs.append((min(a.x, b.x), min(a.y, b.y), max(a.x, b.x), max(a.y, b.y)))
            else:
                other += 1
        elif kind == "re":
            r = item[1]
            segs += [(r.x0, r.y0, r.x1, r.y0), (r.x0, r.y1, r.x1, r.y1),
                     (r.x0, r.y0, r.x0, r.y1), (r.x1, r.y0, r.x1, r.y1)]
        else:
            other += 1
    return segs, other


def _is_grid(box, segs, other, n_rects, rect_origins):
    """True when the cluster is a table grid, not a diagram: only axis-aligned
    strokes, and either rules spanning the whole cluster in both directions or
    cell rectangles laid out in rows and columns."""
    if other:
        return False
    w, h = box[2] - box[0], box[3] - box[1]
    full_h = sum(1 for s in segs if abs(s[1] - s[3]) < 0.5 and (s[2] - s[0]) >= 0.9 * w)
    full_v = sum(1 for s in segs if abs(s[0] - s[2]) < 0.5 and (s[3] - s[1]) >= 0.9 * h)
    if full_h >= 2 and full_v >= 2:
        return True
    if n_rects >= 4 and n_rects * 4 == len(segs):
        cols = len(set(round(x) for x, _y in rect_origins))
        rows = len(set(round(y) for _x, y in rect_origins))
        if cols >= 2 and rows >= 2 and n_rects >= 0.8 * rows * cols:
            return True
    return False


def _vector_figures(page, page_area):
    """Number of vector-drawing clusters that look like a diagram on this page."""
    try:
        drawings = page.get_drawings()
    except Exception:
        return 0
    if not drawings:
        return 0
    if not hasattr(page, "cluster_drawings"):
        return 1 if len(drawings) >= DRAW_PATHS_FIGURE else 0
    try:
        clusters = page.cluster_drawings(drawings=drawings)
    except Exception:
        return 1 if len(drawings) >= DRAW_PATHS_FIGURE else 0
    figures = 0
    for c in clusters:
        box = (c.x0, c.y0, c.x1, c.y1)
        w, h = box[2] - box[0], box[3] - box[1]
        if w < CLUSTER_MIN_SIDE_PT or h < CLUSTER_MIN_SIDE_PT:
            continue
        if _area(box) < CLUSTER_MIN_AREA_RATIO * page_area:
            continue
        items, segs, other, n_rects, origins = 0, [], 0, 0, []
        for d in drawings:
            r = d.get("rect")
            if r is None:
                continue
            cx, cy = (r.x0 + r.x1) / 2.0, (r.y0 + r.y1) / 2.0
            if not (box[0] - 1 <= cx <= box[2] + 1 and box[1] - 1 <= cy <= box[3] + 1):
                continue
            d_items = d.get("items") or []
            items += max(1, len(d_items))
            s, o = _segments(d)
            segs += s
            other += o
            for item in d_items:
                if item[0] == "re":
                    n_rects += 1
                    origins.append((item[1].x0, item[1].y0))
        if items < CLUSTER_MIN_ITEMS:
            continue
        if _area(box) >= FRAME_AREA_RATIO * page_area and items <= 8:
            continue
        if _is_grid(box, segs, other, n_rects, origins):
            continue
        figures += 1
    return figures


def _save_pixmap(pix, path, max_side):
    if max_side and max(pix.width, pix.height) > max_side:
        try:
            from PIL import Image
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            img.thumbnail((max_side, max_side))
            img.save(path)
            return
        except Exception:
            pass
    pix.save(path)


def render_pages(doc, pages, out_dir, name, opts):
    """Render 1-based page numbers to PNG. Returns the folder, or None."""
    pages = sorted(p for p in pages if 1 <= p <= doc.page_count)
    if not pages:
        return None
    pages_dir = os.path.join(out_dir, name + "_pages")
    os.makedirs(pages_dir, exist_ok=True)
    for p in pages:
        pix = doc[p - 1].get_pixmap(dpi=opts.dpi, alpha=False)
        _save_pixmap(pix, os.path.join(pages_dir, "page_%03d.png" % p), opts.max_side)
    return pages_dir


def extract_pdf(path, out_dir, name, opts):
    mu = _pymupdf() if opts.pdf_engine != "poppler" else None
    if mu is None:
        if opts.pdf_engine == "pymupdf":
            return {"status": "error", "message": "PyMuPDF not installed. pip install pymupdf"}
        return extract_pdf_poppler(path, out_dir, name, opts)
    try:
        doc = mu.open(path)
    except Exception as e:
        return {"status": "error", "message": "cannot open PDF: %s" % e}
    if getattr(doc, "needs_pass", False):
        return {"status": "error", "message": "password-protected PDF: ask for an unlocked copy"}
    n = doc.page_count
    if n == 0:
        return {"status": "error", "message": "PDF has no pages"}

    infos = [_page_images(page) for page in doc]
    seen_on = Counter()
    for page_infos in infos:
        for key in set(_image_key(i) for i in page_infos):
            seen_on[key] += 1
    repeated = set(k for k, c in seen_on.items()
                   if c >= IMG_REPEAT_MIN_PAGES and c >= IMG_REPEAT_RATIO * n)

    parts, chars = [], 0
    scanned_pages, figure_pages, blank_pages = [], [], []
    for i, page in enumerate(doc, start=1):
        text = page.get_text("text") or ""
        n_text = len(text.strip())
        chars += n_text
        rect = page.rect
        page_area = max(_area((rect.x0, rect.y0, rect.x1, rect.y1)), 1.0)
        big_images, covering = 0, False
        for info in infos[i - 1]:
            box = info.get("bbox") or (0, 0, 0, 0)
            w, h = box[2] - box[0], box[3] - box[1]
            ratio = _area(box) / page_area
            if ratio >= 0.5:
                covering = True
            if _image_key(info) in repeated:
                continue
            if ratio < IMG_MIN_AREA_RATIO or min(w, h) < IMG_MIN_SIDE_PT:
                continue
            big_images += 1
        vectors = _vector_figures(page, page_area)
        parts.append("\n===== PAGE %d =====\n" % i)
        if n_text < SCANNED_CHAR_PER_PAGE and (covering or big_images):
            scanned_pages.append(i)
            parts.append("[NO TEXT LAYER ON THIS PAGE: scanned image — Read the page visually]\n")
        elif n_text == 0 and not vectors:
            blank_pages.append(i)
        elif big_images or vectors:
            figure_pages.append(i)
            parts.append("[FIGURES ON THIS PAGE: %d image(s), %d vector diagram(s) — Read visually]\n"
                         % (big_images, vectors))
        parts.append(text)

    content_pages = n - len(blank_pages)
    if content_pages and len(scanned_pages) == content_pages:
        status = "scanned"
    elif scanned_pages:
        status = "partial"
    elif figure_pages:
        status = "text+figures"
    else:
        status = "text"
    result = {"status": status, "engine": "pymupdf", "pages": n, "chars": chars,
              "scanned_pages": scanned_pages, "figure_pages": figure_pages}
    if blank_pages:
        result["blank_pages"] = blank_pages
    result["out"] = write_out(out_dir, name, "".join(parts))

    to_render = set(opts.render_pages)
    if opts.render_scanned:
        to_render.update(scanned_pages)
    if opts.render_figures:
        to_render.update(figure_pages)
    if to_render:
        result["rendered_dir"] = render_pages(doc, to_render, out_dir, name, opts)
        result["rendered_pages"] = sorted(p for p in to_render if 1 <= p <= n)
        result["dpi"] = opts.dpi
    doc.close()
    return result


def extract_pdf_poppler(path, out_dir, name, opts):
    """Fallback without PyMuPDF. Page markers and scanned pages work (pdftotext
    separates pages with a form feed); figure detection does not exist here."""
    if not shutil.which("pdftotext"):
        return {"status": "error",
                "message": "no PDF backend: pip install pymupdf (preferred), or install poppler for pdftotext"}
    try:
        raw = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", path, "-"],
                             capture_output=True, timeout=300).stdout
    except Exception as e:
        return {"status": "error", "message": "pdftotext failed: %s" % e}
    pages = raw.decode("utf-8", "replace").split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    n = len(pages)
    if n == 0:
        return {"status": "error", "message": "pdftotext returned no pages"}
    parts, chars, scanned_pages = [], 0, []
    for i, text in enumerate(pages, start=1):
        n_text = len(text.strip())
        chars += n_text
        parts.append("\n===== PAGE %d =====\n" % i)
        if n_text < SCANNED_CHAR_PER_PAGE:
            scanned_pages.append(i)
            parts.append("[LITTLE OR NO TEXT ON THIS PAGE: scanned or blank — Read the page visually]\n")
        parts.append(text)
    status = "scanned" if len(scanned_pages) == n else ("partial" if scanned_pages else "text")
    result = {"status": status, "engine": "poppler", "pages": n, "chars": chars,
              "scanned_pages": scanned_pages, "figure_pages": [],
              "figure_detection": False,
              "note": "poppler fallback: figures are NOT detected and blank pages count as scanned. "
                      "Install pymupdf, or check the pages for diagrams yourself.",
              "out": write_out(out_dir, name, "".join(parts))}
    to_render = set(opts.render_pages)
    if opts.render_scanned:
        to_render.update(scanned_pages)
    to_render = sorted(p for p in to_render if 1 <= p <= n)
    if to_render:
        if shutil.which("pdftoppm"):
            pages_dir = os.path.join(out_dir, name + "_pages")
            os.makedirs(pages_dir, exist_ok=True)
            for p in to_render:
                subprocess.run(["pdftoppm", "-r", str(opts.dpi), "-png", "-f", str(p), "-l", str(p),
                                "-singlefile", path, os.path.join(pages_dir, "page_%03d" % p)],
                               capture_output=True, timeout=300)
            result["rendered_dir"] = pages_dir
            result["rendered_pages"] = to_render
            result["dpi"] = opts.dpi
        else:
            result["note"] += " Rendering needs pymupdf or pdftoppm: read the PDF pages directly instead."
    return result


# ----------------------------------------------------------------- DOCX ------

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MC_NS = "http://schemas.openxmlformats.org/markup-compatibility/2006"
WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
C_NS = "http://schemas.openxmlformats.org/drawingml/2006/chart"
DGM_NS = "http://schemas.openxmlformats.org/drawingml/2006/diagram"
WPG_NS = "http://schemas.microsoft.com/office/word/2010/wordprocessingGroup"
V_NS = "urn:schemas-microsoft-com:vml"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _w(tag):
    return "{%s}%s" % (W_NS, tag)


class _DocxWalker:
    """Text of a WordprocessingML subtree in document order. Tracked insertions
    are kept, tracked deletions dropped (the document as if every change were
    accepted). Text boxes are collected and emitted after their paragraph."""

    def __init__(self, styles, related_parts):
        self.styles = styles
        self.related = related_parts
        self.figures = []          # dicts: kind, name, rid
        self.small_images = 0
        self.tables = 0
        self.ins = 0
        self.dele = 0

    # -- inline content --
    def _inline(self, el, out, boxes):
        for ch in el:
            tag = ch.tag
            if not isinstance(tag, str):
                continue
            if tag == _w("t"):
                out.append(ch.text or "")
            elif tag == _w("tab"):
                out.append("\t")
            elif tag in (_w("br"), _w("cr")):
                out.append("\n")
            elif tag == _w("noBreakHyphen"):
                out.append("-")
            elif tag in (_w("del"), _w("moveFrom")):
                self.dele += 1
            elif tag == "{%s}Fallback" % MC_NS:
                continue                       # duplicate of mc:Choice
            elif tag == _w("txbxContent"):
                boxes.append(ch)
            elif tag == _w("footnoteReference"):
                out.append("[^%s]" % ch.get(_w("id"), "?"))
            elif tag == _w("endnoteReference"):
                out.append("[^e%s]" % ch.get(_w("id"), "?"))
            elif tag == _w("drawing"):
                self._drawing(ch, out)
                self._inline(ch, out, boxes)   # a drawing may hold a text box
            elif tag == _w("pict"):
                if ch.find(".//{%s}imagedata" % V_NS) is not None:
                    self._figure(out, "picture", "", None)
                self._inline(ch, out, boxes)
            elif tag == _w("object"):
                self._figure(out, "embedded object", "", None)
            else:
                if tag in (_w("ins"), _w("moveTo")):
                    self.ins += 1
                self._inline(ch, out, boxes)

    def _drawing(self, drawing, out):
        name = ""
        doc_pr = drawing.find(".//{%s}docPr" % WP_NS)
        if doc_pr is not None:
            name = (doc_pr.get("descr") or doc_pr.get("title") or doc_pr.get("name") or "").strip()
        blip = drawing.find(".//{%s}blip" % A_NS)
        if drawing.find(".//{%s}chart" % C_NS) is not None:
            self._figure(out, "chart", name, None)
        elif drawing.find(".//{%s}relIds" % DGM_NS) is not None:
            self._figure(out, "SmartArt diagram", name, None)
        elif blip is not None:
            extent = drawing.find(".//{%s}extent" % WP_NS)
            if extent is not None:
                try:
                    w_in = int(extent.get("cx", "0")) / 914400.0
                    h_in = int(extent.get("cy", "0")) / 914400.0
                    if w_in < DOCX_ICON_INCH and h_in < DOCX_ICON_INCH:
                        self.small_images += 1
                        return
                except ValueError:
                    pass
            self._figure(out, "picture", name, blip.get("{%s}embed" % R_NS))
        elif drawing.find(".//{%s}wgp" % WPG_NS) is not None:
            self._figure(out, "drawn shapes", name, None)

    def _figure(self, out, kind, name, rid):
        self.figures.append({"kind": kind, "name": name, "rid": rid})
        label = ' "%s"' % name if name else ""
        out.append("\n[FIGURE %d: %s%s — not in the text; Read it visually]\n"
                   % (len(self.figures), kind, label))

    # -- block content --
    def paragraph(self, p):
        out, boxes = [], []
        self._inline(p, out, boxes)
        text = "".join(out).strip("\n")
        prefix = ""
        ppr = p.find(_w("pPr"))
        if ppr is not None:
            style = ppr.find(_w("pStyle"))
            if style is not None:
                sname = self.styles.get(style.get(_w("val"), ""), "").lower()
                m = re.match(r"(heading|titolo|titre|überschrift|ueberschrift)\s*(\d)", sname)
                if m:
                    prefix = "#" * int(m.group(2)) + " "
                elif sname in ("title", "titolo"):
                    prefix = "# "
            if not prefix and ppr.find(_w("numPr")) is not None and text.strip():
                prefix = "- "
        lines = [prefix + text] if text.strip() else []
        for box in boxes:
            inner = self.blocks(box)
            if inner.strip():
                lines.append("[TEXT BOX] " + inner.strip().replace("\n", "\n           "))
        return "\n".join(lines)

    def table(self, tbl):
        self.tables += 1
        rows = []
        for tr in tbl.iter(_w("tr")):
            if self._owner_table(tr) is not tbl:
                continue                       # row of a nested table
            cells = []
            for tc in tr.iter(_w("tc")):
                if self._owner_row(tc) is not tr:
                    continue
                cells.append(self.blocks(tc).strip().replace("\n", " / "))
            rows.append(" | ".join(cells))
        return "--- TABLE %d ---\n%s\n--- END TABLE ---" % (self.tables, "\n".join(rows))

    @staticmethod
    def _owner_table(el):
        p = el.getparent()
        while p is not None and p.tag != _w("tbl"):
            p = p.getparent()
        return p

    @staticmethod
    def _owner_row(el):
        p = el.getparent()
        while p is not None and p.tag != _w("tr"):
            p = p.getparent()
        return p

    def blocks(self, container):
        out = []
        for ch in container:
            tag = ch.tag
            if tag == _w("p"):
                text = self.paragraph(ch)
                if text:
                    out.append(text)
            elif tag == _w("tbl"):
                out.append(self.table(ch))
            elif tag in (_w("sdt"), _w("sdtContent"), _w("customXml"), _w("smartTag"),
                         _w("ins"), _w("moveTo")):
                inner = self.blocks(ch)
                if inner:
                    out.append(inner)
        return "\n".join(out)


def _docx_notes(document, walker, suffix, element, prefix):
    """Footnotes / endnotes / comments live in separate parts that python-docx
    does not expose: read them through the package relationships."""
    try:
        from lxml import etree
    except ImportError:
        return []
    lines = []
    for rel in document.part.rels.values():
        if rel.is_external or not rel.reltype.endswith(suffix):
            continue
        try:
            root = etree.fromstring(rel.target_part.blob)
        except Exception:
            continue
        for node in root.iter(_w(element)):
            if node.get(_w("type")) in ("separator", "continuationSeparator", "continuationNotice"):
                continue
            text = walker.blocks(node).strip()
            if text:
                lines.append("[^%s%s] %s" % (prefix, node.get(_w("id"), "?"), text.replace("\n", " / ")))
    return lines


def _export_docx_figures(document, walker, out_dir, name, opts):
    media_dir = os.path.join(out_dir, name + "_media")
    exported, not_exported = [], 0
    for idx, fig in enumerate(walker.figures, start=1):
        part = document.part.related_parts.get(fig["rid"]) if fig["rid"] else None
        if part is None:
            not_exported += 1
            continue
        ext = os.path.splitext(str(part.partname))[1].lower() or ".bin"
        os.makedirs(media_dir, exist_ok=True)
        target = os.path.join(media_dir, "figure_%02d%s" % (idx, ext))
        if ext in READABLE_IMAGE_EXTS:
            with open(target, "wb") as f:
                f.write(part.blob)
            exported.append(target)
            continue
        try:                                    # EMF/WMF/TIFF/BMP -> PNG when Pillow can
            import io
            from PIL import Image
            img = Image.open(io.BytesIO(part.blob))
            target = os.path.join(media_dir, "figure_%02d.png" % idx)
            img.convert("RGB").save(target)
            exported.append(target)
        except Exception:
            not_exported += 1
    return media_dir if exported else None, exported, not_exported


def extract_docx(path, out_dir, name, opts):
    try:
        import docx
    except ImportError:
        return {"status": "error", "message": "python-docx not installed. pip install python-docx"}
    try:
        document = docx.Document(path)
    except Exception as e:
        return {"status": "error", "message": "cannot open DOCX: %s" % e}
    styles = {}
    try:
        for s in document.styles:
            styles[s.style_id] = s.name or ""
    except Exception:
        pass
    walker = _DocxWalker(styles, document.part.related_parts)
    body_text = walker.blocks(document.element.body)

    margins, seen = [], set()
    side = _DocxWalker(styles, document.part.related_parts)   # logos here are not figures
    for section in document.sections:
        for attr in ("header", "first_page_header", "even_page_header",
                     "footer", "first_page_footer", "even_page_footer"):
            try:
                hf = getattr(section, attr)
                if hf.is_linked_to_previous:
                    continue
                text = side.blocks(hf._element).strip()
            except Exception:
                continue
            if text and text not in seen:
                seen.add(text)
                margins.append("[%s] %s" % (attr.replace("_", " "), text.replace("\n", " / ")))

    parts = []
    if margins:
        parts.append("===== HEADERS / FOOTERS =====\n" + "\n".join(margins))
    parts.append("===== BODY =====\n" + body_text)
    notes = _docx_notes(document, walker, "/footnotes", "footnote", "")
    notes += _docx_notes(document, walker, "/endnotes", "endnote", "e")
    if notes:
        parts.append("===== FOOTNOTES / ENDNOTES =====\n" + "\n".join(notes))
    comments = _docx_notes(document, walker, "/comments", "comment", "c")
    if comments:
        parts.append("===== REVIEW COMMENTS =====\n" + "\n".join(comments))
    full = "\n\n".join(parts) + "\n"

    n_fig = len(walker.figures)
    result = {"status": "text+figures" if n_fig else "text",
              "chars": len(body_text.strip()), "tables": walker.tables, "figures": n_fig,
              "out": write_out(out_dir, name, full)}
    if n_fig:
        result["figure_kinds"] = dict(Counter(f["kind"] for f in walker.figures))
        result["note"] = ("%d figure(s) are marked [FIGURE n] in the text but their content is not "
                          "extracted. Pictures: rerun with --render-figures and Read the exported "
                          "files. Charts/SmartArt/shapes: export the document to PDF and Read that "
                          "page." % n_fig)
        if opts.render_figures:
            media_dir, exported, missing = _export_docx_figures(document, walker, out_dir, name, opts)
            if media_dir:
                result["rendered_dir"] = media_dir
                result["rendered_files"] = [os.path.basename(p) for p in exported]
            if missing:
                result["figures_not_exported"] = missing
    if walker.small_images:
        result["icons_ignored"] = walker.small_images
    if walker.ins or walker.dele:
        result["tracked_changes"] = {"insertions": walker.ins, "deletions": walker.dele}
        result["note"] = (result.get("note", "") + " Tracked changes present: the text shows the "
                          "document with every change accepted.").strip()
    return result


def extract_doc_legacy(path, out_dir, name, opts):
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return {"status": "unsupported",
                "message": "legacy .doc needs LibreOffice (soffice) to convert, or save it as .docx/.pdf first"}
    tmp = os.path.join(out_dir, "_conv_" + name)
    os.makedirs(tmp, exist_ok=True)
    try:
        subprocess.run([soffice, "--headless", "--convert-to", "docx", "--outdir", tmp, path],
                       capture_output=True, timeout=180, check=True)
        converted = [f for f in os.listdir(tmp) if f.lower().endswith(".docx")]
        if not converted:
            return {"status": "error", "message": "LibreOffice produced no .docx"}
        result = extract_docx(os.path.join(tmp, converted[0]), out_dir, name, opts)
        result["converted_from"] = ".doc"
        return result
    except Exception as e:
        return {"status": "error", "message": ".doc conversion failed: %s" % e}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ---------------------------------------------------------------- EXCEL ------

def _cell_text(value, number_format):
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (int, float)) and number_format and "%" in number_format:
        pct = value * 100
        return ("%d%%" % round(pct)) if abs(pct - round(pct)) < 1e-9 else ("%s%%" % round(pct, 6))
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    if hasattr(value, "isoformat"):
        text = value.isoformat()
        return text[:-9] if text.endswith("T00:00:00") else text
    return str(value)


def extract_xlsx(path, out_dir, name, opts):
    """Read twice: once for formulas, once for the values Excel cached at the
    last save. A formula with no cached value (file never opened in Excel after
    it was generated) is flagged instead of silently coming out empty."""
    try:
        import openpyxl
    except ImportError:
        return {"status": "error", "message": "openpyxl not installed. pip install openpyxl"}
    try:
        wb_f = openpyxl.load_workbook(path, data_only=False)
        wb_v = openpyxl.load_workbook(path, data_only=True)
    except Exception as e:
        return {"status": "error", "message": "cannot open workbook: %s" % e}
    parts, chars = [], 0
    formulas, no_value, comments_n, hidden = 0, [], 0, []
    for ws in wb_f.worksheets:
        ws_v = wb_v[ws.title]
        state = "" if ws.sheet_state == "visible" else " (hidden)"
        if state:
            hidden.append(ws.title)
        parts.append("\n===== SHEET: %s%s =====\n" % (ws.title, state))
        notes = []
        for row in ws.iter_rows():
            cells = []
            for cell in row:
                value = cell.value
                is_formula = cell.data_type == "f" or (isinstance(value, str) and value.startswith("="))
                if type(value).__name__ == "ArrayFormula":
                    is_formula, value = True, getattr(value, "text", str(value))
                if is_formula:
                    formulas += 1
                    cached = ws_v[cell.coordinate].value
                    if cached is None:
                        no_value.append("%s!%s" % (ws.title, cell.coordinate))
                        text = "{%s ?NO CACHED VALUE}" % value
                    else:
                        text = "%s {%s}" % (_cell_text(cached, cell.number_format), value)
                else:
                    text = _cell_text(value, cell.number_format)
                if cell.comment is not None and cell.comment.text:
                    comments_n += 1
                    notes.append("NOTE %s: %s" % (cell.coordinate, cell.comment.text.strip().replace("\n", " / ")))
                cells.append(text.replace("\t", " ").replace("\n", " / "))
            while cells and cells[-1] == "":
                cells.pop()
            if cells:
                line = "\t".join(cells)
                parts.append(line + "\n")
                chars += len(line)
        if ws.merged_cells.ranges:
            notes.append("MERGED: " + ", ".join(sorted(str(r) for r in ws.merged_cells.ranges)))
        if notes:
            parts.append("\n".join(notes) + "\n")
    result = {"status": "text", "sheets": len(wb_f.worksheets), "chars": chars,
              "formulas": formulas, "formulas_without_value": len(no_value),
              "out": write_out(out_dir, name, "".join(parts))}
    if comments_n:
        result["cell_comments"] = comments_n
    if hidden:
        result["hidden_sheets"] = hidden
    if no_value:
        result["status"] = "partial"
        result["cells_without_value"] = no_value[:50]
        result["note"] = ("%d formula(s) have no cached value: the file was never recalculated by a "
                          "spreadsheet program. The formula text is in the output; the result is not. "
                          "Ask for a copy saved from Excel/LibreOffice, or compute it and say so."
                          % len(no_value))
    return result


def extract_xls_legacy(path, out_dir, name, opts):
    try:
        import pandas as pd
    except ImportError:
        return {"status": "error",
                "message": "legacy .xls needs pandas + xlrd. pip install pandas xlrd  (or save it as .xlsx)"}
    try:
        sheets = pd.read_excel(path, sheet_name=None, header=None, dtype=str)
    except Exception as e:
        return {"status": "error", "message": ".xls read failed: %s" % e}
    parts, chars = [], 0
    for sname, df in sheets.items():
        parts.append("\n===== SHEET: %s =====\n" % sname)
        text = df.fillna("").to_csv(sep="\t", index=False, header=False)
        parts.append(text)
        chars += len(text)
    return {"status": "text", "sheets": len(sheets), "chars": chars,
            "note": "legacy .xls: values only, formulas and cell comments are not available. "
                    "Save as .xlsx to get them.",
            "out": write_out(out_dir, name, "".join(parts))}


# ---------------------------------------------------------- TEXT / IMAGE ------

def extract_text_file(path, out_dir, name, opts):
    with open(path, "rb") as f:
        raw = f.read()
    encoding = "utf-8"
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        encoding = "cp1252"
        text = raw.decode("cp1252", "replace")
    result = {"status": "text", "chars": len(text.strip()), "out": write_out(out_dir, name, text)}
    if encoding != "utf-8":
        result["note"] = "not UTF-8: decoded as cp1252, check accented characters"
    return result


def convert_image(path, out_dir, name, opts):
    """BMP/TIFF -> PNG, because the Read tool only opens PNG, JPEG, GIF and WebP.
    A multi-page TIFF becomes one PNG per page."""
    pages_dir = os.path.join(out_dir, name + "_pages")
    files = []
    try:
        from PIL import Image, ImageSequence
        with Image.open(path) as img:
            os.makedirs(pages_dir, exist_ok=True)
            for i, frame in enumerate(ImageSequence.Iterator(img), start=1):
                page = frame.convert("RGB")
                if opts.max_side and max(page.size) > opts.max_side:
                    page.thumbnail((opts.max_side, opts.max_side))
                target = os.path.join(pages_dir, "page_%03d.png" % i)
                page.save(target)
                files.append(target)
    except ImportError:
        mu = _pymupdf()
        if mu is None:
            return {"status": "error",
                    "message": "BMP/TIFF must be converted to PNG before reading: pip install pillow"}
        try:
            doc = mu.open(path)
            os.makedirs(pages_dir, exist_ok=True)
            for i, page in enumerate(doc, start=1):
                target = os.path.join(pages_dir, "page_%03d.png" % i)
                _save_pixmap(page.get_pixmap(alpha=False), target, opts.max_side)
                files.append(target)
            doc.close()
        except Exception as e:
            return {"status": "error", "message": "image conversion failed: %s" % e}
    except Exception as e:
        return {"status": "error", "message": "image conversion failed: %s" % e}
    if not files:
        return {"status": "error", "message": "image has no frames"}
    return {"status": "image", "pages": len(files), "rendered_dir": pages_dir,
            "read": files[0] if len(files) == 1 else pages_dir,
            "message": "converted to PNG (%d page(s)): Read the PNG, the original format is not readable"
                       % len(files)}


# -------------------------------------------------------------- DISPATCH ------

def extract_one(path, name, out_dir, opts):
    ext = os.path.splitext(path)[1].lower()
    base = {"file": path, "ext": ext}
    try:
        if ext == ".pdf":
            res = extract_pdf(path, out_dir, name, opts)
        elif ext == ".docx":
            res = extract_docx(path, out_dir, name, opts)
        elif ext == ".doc":
            res = extract_doc_legacy(path, out_dir, name, opts)
        elif ext in EXCEL_EXTS:
            res = extract_xlsx(path, out_dir, name, opts)
        elif ext == ".xls":
            res = extract_xls_legacy(path, out_dir, name, opts)
        elif ext in TEXT_EXTS:
            res = extract_text_file(path, out_dir, name, opts)
        elif ext in READABLE_IMAGE_EXTS:
            res = {"status": "image", "read": path,
                   "message": "standalone image: read it directly with the Read tool"}
        elif ext in CONVERT_IMAGE_EXTS:
            res = convert_image(path, out_dir, name, opts)
        else:
            res = {"status": "unsupported",
                   "message": "extension %s not handled: convert to PDF or DOCX first" % ext}
    except Exception as e:                      # never let one bad file stop the batch
        res = {"status": "error", "message": "%s: %s" % (type(e).__name__, e)}
    base.update(res)
    return base


def _is_distilled_dir(path):
    try:
        return any(INDEX_RE.match(n) for n in os.listdir(path))
    except OSError:
        return False


def iter_inputs(target, out_abs):
    """Yield (absolute path, path relative to target). Skips what this skill
    itself writes: the work dir, any distilled set (a folder holding 00_INDEX /
    00_INDICE), and the _obsoleti history. Skipped folders are reported."""
    if os.path.isfile(target):
        yield os.path.abspath(target), os.path.basename(target)
        return
    root_abs = os.path.abspath(target)
    for root, dirs, files in os.walk(root_abs):
        keep = []
        for d in sorted(dirs):
            full = os.path.join(root, d)
            reason = None
            if os.path.normcase(os.path.abspath(full)) == os.path.normcase(out_abs):
                reason = "work dir of this run"
            elif os.path.exists(os.path.join(full, MARKER)):
                reason = "work dir of a previous run"
            elif d.lower() in SKIP_DIR_NAMES:
                reason = "history or tooling folder"
            elif _is_distilled_dir(full):
                reason = "distilled set (holds 00_INDEX / 00_INDICE)"
            if reason:
                report({"skipped_dir": full, "reason": reason})
            else:
                keep.append(d)
        dirs[:] = keep
        if root == root_abs and _is_distilled_dir(root):
            report({"skipped_dir": root, "reason": "distilled set (holds 00_INDEX / 00_INDICE)"})
            dirs[:] = []
            continue
        for f in sorted(files):
            low = f.lower()
            if low.startswith("~$") or low.startswith(".") or low in SKIP_FILE_NAMES:
                continue
            if low.endswith((".tmp", ".lnk")):
                continue
            full = os.path.join(root, f)
            yield full, os.path.relpath(full, root_abs)


def load_manifest(out_dir):
    path = os.path.join(out_dir, MANIFEST)
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data.get("sources"), dict):
                return data
        except (OSError, ValueError):
            pass
    return {"version": 1, "sources": {}}


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")   # file names are not always cp1252
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="Extract text from documents for doc-distiller (local only).")
    ap.add_argument("target", help="source file or folder")
    ap.add_argument("--out", default="_extracted",
                    help="work dir for extracted text (default: _extracted). It holds clear-text "
                         "copies of the sources: keep it out of version control and delete it when done.")
    ap.add_argument("--render-scanned", action="store_true",
                    help="render pages without a text layer to PNG")
    ap.add_argument("--render-figures", action="store_true",
                    help="render PDF pages flagged as holding figures; export DOCX pictures")
    ap.add_argument("--render-pages", default="", metavar="LIST",
                    help="also render these PDF pages, e.g. 3,7-9 (when the detector missed a figure)")
    ap.add_argument("--dpi", type=int, default=110,
                    help="render resolution (default 110: readable body text at a modest image cost; "
                         "raise to 150-200 for small print)")
    ap.add_argument("--max-side", type=int, default=2000,
                    help="downscale rendered/converted images whose long side exceeds this many pixels "
                         "(0 = never)")
    ap.add_argument("--pdf-engine", choices=("auto", "pymupdf", "poppler"), default="auto",
                    help="auto = PyMuPDF if installed, else pdftotext")
    args = ap.parse_args()
    try:
        args.render_pages = parse_pages(args.render_pages)
    except ValueError:
        ap.error("--render-pages wants numbers and ranges, e.g. 3,7-9")

    if not os.path.exists(args.target):
        report({"status": "error", "message": "target not found: %s" % args.target})
        sys.exit(2)

    out_abs = os.path.abspath(args.out)
    os.makedirs(out_abs, exist_ok=True)
    with open(os.path.join(out_abs, MARKER), "w", encoding="utf-8") as f:
        f.write("doc-distiller work dir: clear-text copies of source documents. Safe to delete.\n")

    manifest = load_manifest(out_abs)
    owners = {}                                   # output name -> source that owns it
    for key, rec in manifest["sources"].items():
        if rec.get("name"):
            owners[rec["name"].lower()] = key

    counts, n = Counter(), 0
    for full, rel in iter_inputs(args.target, out_abs):
        n += 1
        key = os.path.normcase(os.path.abspath(full))
        name = out_name_for(rel)
        owner = owners.get(name.lower())
        if owner is not None and owner != key:
            res = {"file": full, "ext": os.path.splitext(full)[1].lower(), "status": "error",
                   "message": "output name '%s.txt' is already used by %s. Run on the common parent "
                              "folder (names then carry the sub-path) or use another --out."
                              % (name, manifest["sources"].get(owner, {}).get("file", owner))}
        else:
            owners[name.lower()] = key
            res = extract_one(full, name, out_abs, args)
            res["name"] = name
            res["rel"] = rel.replace("\\", "/")
            manifest["sources"][key] = res
        counts[res["status"]] += 1
        report(res)

    manifest_path = os.path.join(out_abs, MANIFEST)
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    report({"summary": {"files": n, "by_status": dict(counts), "manifest": show(manifest_path)}})
    if n == 0:
        sys.exit(2)
    sys.exit(1 if counts.get("error") else 0)


if __name__ == "__main__":
    main()
