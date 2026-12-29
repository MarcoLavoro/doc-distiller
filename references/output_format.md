# Output format & conventions

This defines exactly what the distilled files look like. The output is **plain
`.txt`** with ASCII-box tables: no markup to pay for, and it renders the same
everywhere. Use markdown only if the user explicitly asks for it.

In this file: File set · Citation convention · Index template (`00`) and
routing table · Sources/conflicts template (`01`) · Topic file template ·
What to drop vs keep.

Match the **source language** in all output content (Italian sources →
Italian headings and prose; English → English). The structural keywords below
are shown in both; pick the set that matches the sources.

## File set

| File | Role |
|------|------|
| `00_INDEX.txt` / `00_INDICE.txt` | Master index: registry one-liners, split-files table, routing table, "topic → source" provenance map. **Always loaded first**, so nothing else goes here: no table of contents (each topic file carries its own), no per-source detail. |
| `01_SOURCES_CONFLICTS.txt` / `01_FONTI_INCONGRUENZE.txt` | Per-source detail (id, file path, date, pages, scope, status, supersede chain), the resolved-conflicts table, precedence rules, the "obsolete / ignore" list and the "intentionally dropped" list. |
| `NN_<TOPIC>.txt` | One self-contained file per topic (`02_...`, `03_...`). Numbered in reading order. |

Number topics so related material is adjacent. Keep each topic file focused
enough that a reader loads one file to answer one area of question.

## Citation convention

Every non-trivial statement carries an inline source tag in square brackets:
the source id, then **where** in that source. One form per kind of source:

| Form | Use for |
|------|---------|
| `[7 p.12]`, `[7 p.12-14]` | a PDF or any paged source: the page (the extractor writes `===== PAGE n =====` markers) |
| `[7 §4.2]`, `[7 p.12 §4.2]` | a numbered section, alone when there are no pages (Word), or after the page |
| `[7 sheet:Plans]` | a spreadsheet: the sheet name |
| `[7 fig.2]` | a figure of a Word file, numbered as the extractor marks it (`[FIGURE 2: ...]`) |
| `[7]` | only when the source has no finer place: a one-page file, an image, a short Word note |

- `[8 p.3]/[4 p.9]` — several documents state it; the authoritative one first.
- When a value is the *resolution of a conflict*, tag it with the winning doc
  and cross-reference the conflict id, e.g. `seat_hold_mode is a single value
  [12 §3.1] (see I9)`.
- Sets written with the older `[7 pag.12]` form stay valid: `coverage_check.py`
  reads `pag.` as `p.`. Write `p.` in anything new.

The contract: a reader who doubts any line can open the cited document at that
page and check it. Never write an un-sourced spec claim. `coverage_check.py`
enforces the mechanical half: every cited id exists, every current source is
cited, every scanned or figure page is cited by page.

## Index file template (`00_INDICE`)

```
================================================================================
 <PROJECT NAME> — COMPLETE SPECIFICATION DOCUMENTATION
================================================================================
 Replaces all source files in <sources-folder>/. Contains ALL specs, schemas,
 APIs, entities and everything to be implemented. Does NOT contain work status.
================================================================================
 ORIGINAL SOURCES (<N> documents). Organised in:
   - <sources-folder>/CURRENT/   -> latest version of each document
   - <sources-folder>/OBSOLETE/  -> superseded versions (history)

   [1] <title> (<date>) — CURRENT
   [2] <title> (<date>) — superseded by [9]  OBSOLETE
   ...
   [N] <title> (<date>) — CURRENT  (key changes vs [M]: +field_x; renamed y->z)
================================================================================
 CREATED: <YYYY-MM-DD>  |  LAST UPDATE: <YYYY-MM-DD>
   (aligned to [N] <doc> <date> + ...)
================================================================================
  SPLIT INTO FILES BY TOPIC (read only the file you need):
  +----+------------------------------+----------------------------------+
  | #  | File                         | Contents                         |
  +----+------------------------------+----------------------------------+
  | 00 | 00_INDICE.txt                | This file — general index        |
  | 01 | 01_FONTI_INCONGRUENZE.txt    | Sources + resolved conflicts     |
  | 02 | 02_<TOPIC>.txt               | ...                              |
  +----+------------------------------+----------------------------------+
  Always read 00 + the topic file you need.
================================================================================
  MAP "WHICH INFO IS IN WHICH SOURCE" (topic -> spec file -> source doc)
  +------------------------------+-----------+-------+-------------------------+
  | Topic                        | spec file | Src   | Source document         |
  +------------------------------+-----------+-------+-------------------------+
  | <topic>                      | 02        | [1]   | <doc title>             |
  +------------------------------+-----------+-------+-------------------------+
================================================================================
```

The "WHICH INFO IS IN WHICH SOURCE" map is required: it lets a reader trace
any subject to the physical document. There is no table of contents in `00`:
the split-files table says what each file holds, and a long topic file opens
with its own section → line-range map.

### Routing table (read-time efficiency)

Also include a **routing table** so a reader loads the *minimum* — the single
biggest token saver. Map a likely question/intent to the one file that answers
it, and note each file's token budget so updates stay lean:

```
  ROUTE: "I need to ..." -> read ONLY
  +--------------------------------------+-----------------+--------+
  | If you need...                       | read only       | ~tok   |
  +--------------------------------------+-----------------+--------+
  | the API routes / request-response    | 03              | 210    |
  | a data-model field / type            | 04              | 90     |
  | per-plan limits                      | 05              | 80     |
  | why two docs disagree / provenance   | 01              | 480    |
  +--------------------------------------+-----------------+--------+
```

Keep `00_INDEX` itself as small as possible — it is loaded every session, so
its tokens are a recurring cost. Get the numbers from
`scripts/measure_tokens.py`: they are an estimate (characters over a
pessimistic ratio, not the model's tokenizer), good for comparing files and
spotting one that grew. Its defaults are the budgets: about 900 for `00`,
2000 for a topic file.

## Sources/conflicts template (`01_FONTI_INCONGRUENZE`)

Five blocks, in this order:

```
 1.1 Source list
    [1] "<exact title>"
        File: <path of the file, relative to the docs root>
        Date: <date>  |  Pages: <n>  |  Rev: <rev if any>
        Scope: <one-paragraph description of what this doc covers>
        [if superseded] ⚠️ SUPERSEDED by [M] (<date>).
        [if newest of a chain] Newest/most authoritative for <area> (supersedes [a],[b]).
        Key changes vs [previous]:
          - <bullet of what changed>

 1.2 Resolved conflicts (table)
    ID | Theme | Documents in conflict | Decision (winner)
    ---+-------+-----------------------+------------------
    I1 | <theme> | [7 p.4]: <what 7 says> ; [8 p.2]: <what 8 says> | [7] (<why>)

 1.3 Precedence rules
    <numbered rules: which source wins for which area, and why>

 1.4 Obsolete / ignore
    <documents or files that must NOT be used as reference, and why>

 1.5 Intentionally dropped
    <token or passage> | <source and page> | <why it is not a specification>
```

The `File:` line is what ties an id to a physical file: `coverage_check.py`
matches every extracted source to the entry whose `File:` names it, so write
the sub-path when two sources share a file name (`backend/spec.pdf`,
`frontend/spec.pdf`). Start an entry line with `[N]` only in the source list.

"Intentionally dropped" keeps deliberate omissions visible: a number or name
that is in a source but is not a specification (a letterhead phone number, a
page count) goes here with the reason, instead of disappearing.

The conflicts table is the audit record of every disagreement you found and how
it was settled — by rule or by asking the user. Unresolved conflicts (awaiting
the team/user) stay in the table marked as pending, with the hypothesis noted.

## Topic file template (`NN_<TOPIC>`)

```
================================================================================
 <N>. <TOPIC TITLE>
================================================================================

 <N.1> <Subsection>
    <terse spec prose, each claim sourced [k p.x]>

    Schema (canonical):
    {
      "field": <type>,        // [k p.x] description, constraints
      ...
    }

    Rules:
      - <validity rule> [k p.x]
      - <edge case> [k p.x §y]
```

Guidelines for topic files:
- **One canonical schema**, not one per source revision. If revisions changed
  the schema, show the current schema and add a short "changes by revision" note
  citing each rev — don't paste three near-identical JSON blocks.
- **Schemas as compact field tables, not pretty-printed JSON.** For a flat
  schema, `field | type | req | notes [k p.x]` is far denser than indented `{ }`
  blocks and just as precise. Reserve real JSON for genuinely nested structures
  where the shape itself carries meaning.
- **Slice-readable big files.** If a topic file passes ~150 lines, add a
  `section → line-range` map at the very top so a reader can Read just the part
  it needs (Read takes offset/limit) rather than the whole file:
  ```
  IN THIS FILE (read the slice you need):
    6.1 Schema ......... lines 8-60
    6.6 Ticket object .. lines 180-240
    6.7 Events ......... lines 240-300
  ```
  Update the ranges when you edit the file.
- Use ASCII tables for enums, field lists, and mappings — denser than prose.
- Keep every field, enum value, default, and constraint. Compression is about
  cutting redundancy and fluff, not specifications.
- Cross-reference other topic files by number (`see 05 §6.6`) instead of
  repeating content.
- **Capture figures.** When a source carries a diagram, schema, flowchart or
  screenshot (the extractor lists `figure_pages` for a PDF and marks
  `[FIGURE n]` in a Word file), reproduce its content in the topic file — as
  precise prose, an ASCII diagram, or a table — and cite it `[N p.X]` or
  `[N fig.n]`. A figure is a spec; never let it vanish because only the text
  was extracted. Example:

  ```
  Entry flow (from [1 p.3], diagram):
    Reader ─scan_ticket→ Turnstile ─POST /gates/open→ AccessService
                              │
                              └─ shows GateStatus on the display
  ```

## What to drop vs keep

DROP: marketing/vision fluff that restates the obvious, repeated boilerplate
headers, duplicate schemas across revisions, work-in-progress / TODO / progress
status, rhetorical filler.

KEEP: every schema field, enum value, API route and method, request/response
shape, validation rule, default value, edge case, naming convention, and any
explicit cross-document decision. When in doubt, keep it with a citation.
