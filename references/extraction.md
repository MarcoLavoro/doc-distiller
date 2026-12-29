# Extraction details

`scripts/extract_text.py` is the cheap path: it pulls plain text out of sources
so you read KBs of text, not whole binaries. Run it first; fall back to visual
reading only for what it flags.

In this file: Usage · The work dir · Reading the report · Figures · Per-format
notes · Dependencies · Cost discipline.

## Usage

`<skill-dir>` is the folder of this skill (the one that contains `SKILL.md`), not the
project: a path relative to the working directory would not find the script.

```bash
# a folder (walked recursively) or one file
python "<skill-dir>/scripts/extract_text.py" "<sources-folder>" --out <work-dir>

# also render to PNG the pages with no text layer and the pages with figures
python "<skill-dir>/scripts/extract_text.py" "<file>" --out <work-dir> --render-scanned --render-figures

# render chosen pages only
python "<skill-dir>/scripts/extract_text.py" "<file>" --out <work-dir> --render-pages 3,7-9
```

Other options: `--dpi` (default 110, enough for text and diagrams; raise it to
150–200 for small print), `--max-side` (longest side of a rendered image in
pixels, default 2000; 0 = no limit), `--pdf-engine auto|pymupdf|poppler`.
Needs Python 3.9 or newer. Exit code: 0 done, 1 at least one file in `error`,
2 nothing to process.

## The work dir

- **Where.** By convention `<docs-root>/_extracted`. Pass `--out` explicitly:
  the default `_extracted` is relative to the current directory.
- **What is inside.** One `<name>.txt` per source, `<name>_pages/` for rendered
  pages, `<name>_media/` for pictures exported from a DOCX, and
  `_manifest.json`, the record `coverage_check.py` reads (it is merged across
  runs, so a second run on one more file keeps the earlier entries).
- **Names.** `<name>` is the path relative to the folder you passed, with `/`
  turned into `__` and the extension kept: `backend/spec.pdf` →
  `backend__spec.pdf.txt`. Two sources never share an output. Extracting single
  files from different folders into the same work dir can still clash: the
  second one gets `status: error` and the message says to run on the common
  parent folder.
- **It is never re-read as a source.** The extractor drops a marker file in the
  work dir and skips, on any later run, every folder holding that marker, every
  distilled set (a folder with `00_INDEX*` / `00_INDICE*`), `_obsolete/` and
  `_obsoleti/`. Each one is reported as `skipped_dir`, so a skip is visible.
- **Confidentiality.** It holds clear-text copies of the sources. Inside a git
  repository add `_extracted/` to `.gitignore`; delete it at the end when the
  documents are confidential (Update mode re-extracts what it needs). The
  scripts send nothing anywhere; the texts and page images you then read reach
  the model like any other file you read.

## Reading the report

One JSON line per file, then a `summary` line.

| status | meaning | your action |
|--------|---------|-------------|
| `text` | everything came out as text | read the `.txt` in `out` |
| `text+figures` | text came out, some content is visual | read the `.txt`, then the `figure_pages` (PDF) or `[FIGURE n]` items (DOCX) visually |
| `partial` | some pages have no text layer, or some spreadsheet formulas have no stored result | read the `.txt`; Read the `scanned_pages` visually; see `note` |
| `scanned` | PDF with no text layer at all | `--render-scanned`, then Read the PNGs in `<name>_pages/` |
| `image` | standalone image | Read the file named in `read` |
| `unsupported` | format not handled | convert it (the message says to what) or ask the user |
| `error` | see `message` | usually a missing library with the `pip` hint, a password, or a name clash |

A source in `error` or `unsupported` is not covered: say so, do not register it
as if it had been read. `note`, when present, states a limit of that extraction
(tracked changes accepted, formulas without value, fallback engine).

## Figures

Text extraction drops whatever is drawn. The extractor marks those places so
you read them visually and capture them in a topic file with the page.

- **PDF.** `figure_pages` lists the pages; the `.txt` carries
  `[FIGURES ON THIS PAGE: ... — Read visually]` under the page marker. A page is
  flagged for a raster image that is neither tiny (under 2% of the page or
  thinner than 36 pt) nor page decoration (the same image on at least half of
  the pages, 3 or more: letterhead, watermark), or for a cluster of vector
  drawings that is large enough, made of several strokes and not a table grid
  (only full-width and full-height rules, or cells laid out in rows and
  columns). Cite `[N p.X]`.
- **DOCX.** A Word file has no pages: each picture, chart, SmartArt, drawn
  shape or embedded object is marked in place as `[FIGURE n: ...]` and counted
  in `figures`. Pictures are exported with `--render-figures`; charts, SmartArt
  and shapes are not exportable: ask for a PDF export of the document and read
  that page. Cite `[N fig.n]`.
- **It is a heuristic.** It can miss a small diagram or flag a decorated page.
  The thresholds are constants at the top of the script (`CLUSTER_MIN_ITEMS`,
  `IMG_MIN_AREA_RATIO`, ...): change them there when a document set needs it,
  and when a page "refers to the figure below" but is not flagged, look at it.
- **Alternative to rendering.** If the Read tool of your environment opens PDFs
  by page range, reading the flagged pages of the PDF itself gives the same
  result without `--render-*`.

## Per-format notes

- **PDF (text)** — PyMuPDF (`import pymupdf`, with the older `fitz` name as
  fallback). Page markers `===== PAGE n =====` let you cite pages. A password
  protected PDF is an `error`.
- **PDF without PyMuPDF** — falls back to poppler's `pdftotext`: text and page
  markers only. Figures are **not** detected (`figure_detection: false`) and
  rendering needs `pdftoppm`. Treat every page that mentions a figure as
  suspect, or install PyMuPDF.
- **PDF (scanned)** — no OCR is run. `--render-scanned` writes page PNGs; Read
  those. Installing an OCR engine is not needed and not used.
- **Word `.docx`** — walked in document order: paragraphs and tables where they
  are, headings as `#`, list items as `- `, then headers/footers, footnotes,
  endnotes and comments in their own blocks, text boxes as `[TEXT BOX]`.
  Tracked changes are read as accepted (insertions kept, deletions dropped;
  counts in `tracked_changes`). Automatic numbering ("1.2") is not stored as
  text, so cite a heading by its title.
- **Word `.doc` (legacy)** — needs LibreOffice (`soffice`) to convert. If
  absent, `unsupported`: ask the user to re-save as `.docx` or PDF.
- **Excel `.xlsx` / `.xlsm`** — read twice, formulas and stored results. A
  formula cell is written `value {=FORMULA}`; one never recalculated by a
  spreadsheet program is `{=FORMULA ?NO CACHED VALUE}`, counted in
  `formulas_without_value` and the file is `partial`: report the formula, and
  if you compute the result yourself say that you did. Percent formats are
  rendered (`15%`), cell comments as `NOTE A1: ...`, hidden sheets are named.
  Each sheet is tab-separated rows under `===== SHEET: name =====`; cite
  `[N sheet:name]`.
- **Excel `.xls` (legacy)** — `pandas` + `xlrd`, values only, no formulas.
- **Text (`.txt`, `.md`, `.csv`, ...)** — copied as UTF-8; a non-UTF-8 file is
  decoded as cp1252 and the `note` says to check accented characters.
- **Images** — read directly with the Read tool (Claude reads images visually).
  `.bmp`, `.tif` and `.tiff` are not readable as they are: they are converted
  to PNG in `<name>_pages/`, one file per page of a multi-page TIFF.

## Dependencies

All optional and per format, listed with versions and licences in
`scripts/requirements.txt`. A virtual environment keeps them out of the system
Python:

```bash
python -m venv .venv
.venv/Scripts/pip install -r "<skill-dir>/scripts/requirements.txt"   # Windows
.venv/bin/pip install -r "<skill-dir>/scripts/requirements.txt"       # macOS, Linux
```

A missing library never stops the run: that one file reports `error` with the
install hint and the others go on. PyMuPDF is AGPL-3.0 (or commercial): fine to
run locally, relevant only if you ship it inside a product.
`coverage_check.py` and `measure_tokens.py` use the standard library only.

## Cost discipline

Reading a page visually costs many tokens: that is exactly what this skill
exists to avoid.

- Always take the text path first.
- Read visually only what the report flags (`scanned_pages`, `figure_pages`,
  `[FIGURE n]`, `image`).
- Never load a whole text PDF as images "to be safe".
