---
name: doc-distiller
description: >-
  Distill a folder of source documents (PDF incl. scanned, Word, Excel, images) into a compact, indexed set of plain-text spec files, cheap to keep in context, every fact cited to its source and page, plus a check that no source, figure, identifier or number was dropped. Use to distill / condense / index documentation or specs for AI use, to UPDATE the distilled set when a source changes or a new one arrives, or to write the "instructions for the AI to build the project" file from it. Italian triggers: «trasforma la documentazione», «specifiche leggibili», «risparmiare contesto», «aggiorna i documenti distillati». Not for a one-off summary, nor for writing or fixing a README or code docs.
---

# doc-distiller

Turn a pile of source documents into a lean, indexed spec set that is read a few hundred tokens at a time, with a checkable trail from every claim back to its source page.

You compress by removing *redundancy* (repeated prose, marketing, near-duplicate schemas across revisions), never specifications: every schema field, enum value, route, constraint and edge case survives. Unsure whether a detail matters → keep it, cited. "Nothing lost" is a goal you verify, not a property of the format: `scripts/coverage_check.py` proves the mechanical part, the meaning of prose and figures stays yours to re-read.

The principles below hold in every mode; open a reference only for the step you are on.

## Which step → which file

| When | Open |
|---|---|
| **Distill** (first run): "make these docs AI-readable" | `references/workflow_modes.md` §Mode 1 |
| **Update**: "this doc has a new version" | `references/workflow_modes.md` §Mode 2 |
| **Add**: "here's a new document" | `references/workflow_modes.md` §Mode 3 |
| Two sources disagree | `references/workflow_modes.md` §Conflict resolution |
| Before writing or patching any spec file | `references/output_format.md`: file templates, citation forms, table style |
| A source reports `error`, has no text layer or has figures; a library is missing | `references/extraction.md` |
| **Build file**, only when asked: "write instructions for the AI to build the project" | `references/build_instructions.md` |

## Folder layout

Output lives next to the sources. Names follow the source language.

```
<docs-root>/
  SOURCES_CURRENT/      latest version of each source
  SOURCES_OBSOLETE/     superseded versions (never deleted)
  distilled/            THE OUTPUT
    00_INDEX.txt              registry one-liners, routing, topic → source map
    01_SOURCES_CONFLICTS.txt  source detail, conflicts, precedence, dropped items
    NN_<TOPIC>.txt            one self-contained file per topic
  _obsolete/            distilled files replaced by a rewrite (kept)
  _extracted/           work dir of the extractor, not output
```

Italian sources: `DOCUMENTAZIONE_CORRENTE/`, `DOCUMENTAZIONE_OBSOLETA/`, `specifiche/` with `00_INDICE.txt` and `01_FONTI_INCONGRUENZE.txt`, `_obsoleti/`. If a layout already exists, **adopt it**: read its index first and continue its numbering, naming and style.

## Core principles

1. **Stable source registry.** Each *physical* document gets an id `[N]`, mapped in `01` to its file, date, scope and supersede chain. Ids are never reused: a new version gets a new id, the old one is marked "superseded by [M]".
2. **Split by topic, not by document.** A topic file is understandable on its own plus the index.
3. **Cite every claim, with the place**: `[N p.12]`, `[N §4.2]`, `[N sheet:Plans]`, `[N fig.2]`. Sources agree → cite the most authoritative. They disagree → conflict (5).
4. **Dedupe, don't summarise.** Savings come from collapsing N schema revisions into one canonical schema (noting what each revision changed), terse phrasing and ASCII tables. Keep "WHAT to build"; drop progress reports. **Figures count**: a diagram in a source is part of the spec, so capture it (described or redrawn in ASCII) with its page.
5. **Conflicts: ask, don't guess.** A clear rule (newer revision wins, the dedicated document wins for its area) → apply it and record the rule. No rule → stop, `AskUserQuestion`, record the decision in the conflicts table.
6. **Never destroy.** Superseded sources move to the OBSOLETE folder, replaced distilled files to `_obsolete/`. Confirm with the user before moving files.
7. **Never abbreviate identifiers** (field names, enum values, routes): it breaks grep and the coverage check.

## Read-time efficiency

The output is read far more often than it is written, so the real waste is **reading more than needed**.

- **`00` stays lean**: it is the only file loaded every session. Registry one-liners, the routing table ("to answer about X → read *only* file Y") and the topic → source map; no table of contents, no per-source detail.
- **Slice-readable big files**: past ~150 lines, a `section → line-range` map at the top.
- **Field tables over pretty-printed JSON** for flat schemas (`name | type | req | notes`).

## Extract, write, check

```bash
python "${CLAUDE_SKILL_DIR}/scripts/extract_text.py" <source-file-or-folder> --out <docs-root>/_extracted
```

Extraction runs locally (no OCR or conversion service). The work dir holds clear-text copies of the sources: keep it out of version control and delete it when the documents are confidential. Libraries are per format, listed in `scripts/requirements.txt`; a missing one fails that file only and prints the `pip` hint.

One JSON line per file. Act on `status`:

- `text` → read the `.txt` named in `out`.
- `text+figures` → also read visually the `figure_pages` (PDF) or the `[FIGURE n]` items (DOCX): rerun with `--render-figures` and Read the images.
- `partial` / `scanned` → the `scanned_pages` have no text layer: rerun with `--render-scanned` and Read the page images.
- `image` → Read the file named in `read`.
- `error` / `unsupported` → tell the user; a source you could not read is not covered.

Read visually **only** what is flagged: reading every page as an image defeats the purpose.

After writing or patching, in every mode:

```bash
python "${CLAUDE_SKILL_DIR}/scripts/coverage_check.py" <distilled-folder> --work <docs-root>/_extracted
python "${CLAUDE_SKILL_DIR}/scripts/measure_tokens.py" <distilled-folder>
```

`coverage_check.py` fails on a source missing from the registry, a dangling citation, an uncited visual page, or an identifier, route or number absent from the output: fix and rerun until it passes, then report the result and its limits (`references/workflow_modes.md` §Check). `measure_tokens.py` gives an *estimate* per file (not the model's tokenizer): use it to fill the routing table and to spot a file that outgrew its budget.
