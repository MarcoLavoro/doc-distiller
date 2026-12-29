# Workflow modes

Step-by-step for each mode. All modes share the core principles in SKILL.md and
the templates in `output_format.md`, and all of them end with the same **Check**.

In this file: Mode 1 Distill · Mode 2 Update · Mode 3 Add · Check · Conflict
resolution.

---

## Mode 1 — Distill (first run, from scratch)

1. **Inventory** the source folder; guess current-vs-superseded from filenames.
2. **Extract** all sources into the work dir (`scripts/extract_text.py`, see
   `extraction.md`). Read visually what the report flags; note every file in
   `error` / `unsupported`.
3. **Build the registry** `[N]` and supersede chains; move superseded sources to
   the OBSOLETE folder (confirm before moving).
4. **Detect & resolve conflicts** (see "Conflict resolution" below).
5. **Plan the topic split**; share the plan with the user before writing.
6. **Write** topic files, then `01`, then `00`.
7. **Check** (below).

---

## Mode 2 — Update (a source document has a new version)

The user has a newer version of a document already in the registry. The job is
to fold the changes in **without losing the old version or silently changing
specs**.

1. **Identify the target.** Which registry id `[M]` does this new file replace?
   If unsure, match by title/scope and confirm with the user.
2. **Extract both** the new file and the old version (the old text may still be
   in the work dir; if not, extract the old file again).
3. **Diff semantically.** Compare new vs old at the level of *specifications*,
   not formatting. You care about: added fields/enums/routes, renamed fields,
   removed items, changed defaults/constraints, changed schemas. Ignore pure
   re-pagination and rewording. A quick `diff` of the two extracted `.txt` files
   is a useful first pass, but read the changed regions to classify them as real
   spec changes vs cosmetic.
4. **Archive the old source — never delete.** Move the old physical file to the
   OBSOLETE folder, renaming with a `[OBSOLETE rev YYYY-MM-DD]` (or
   `[OBSOLETO rev YYYY-MM-DD]`) suffix using the *old* version's date. Put the
   new file in the CURRENT folder. Confirm file moves with the user. Update the
   `File:` line of `[M]` to the new location.
5. **Assign a new id** `[N]` to the new version (next free number). Mark `[M]`
   as "superseded by [N]" in the registry. Keep `[M]` in the registry — the
   chain is part of the history.
6. **Patch affected topic files.** For each real change, update the relevant
   topic file: change the spec, update the citation to `[N p.X]`, and if it
   changed a previously-stated value, note it. Facts the new version confirms
   are re-cited to `[N]` too, so no current fact rests on a superseded source.
   Don't rewrite untouched topics.
7. **Re-check conflicts.** A change may now agree or disagree with another
   current document. If it creates a new conflict, resolve it (rule or ask).
8. **Record the diff** in `01` under `[N]`: "Key changes vs [M]: ...". This is
   how a reader understands what each revision did.
9. **Refresh `00`**: registry one-liners, supersede chain, the LAST UPDATE line.
10. **If a whole distilled file was substantially rewritten**, move the previous
    version of *that distilled file* to `_obsolete/` before overwriting, so the
    distilled history is preserved too.
11. **Check** (below), with the new file extracted in the work dir.

---

## Mode 3 — Add (a brand-new document, no prior version)

1. **Extract** the new document; read visually what the report flags.
2. **Assign a new id** `[N]` (by date order if you can; appending is fine if it
   is the newest).
3. **Place** the file in the CURRENT folder.
4. **Classify content.** Which existing topics does it touch? Does it introduce
   a genuinely new topic (a new topic file) or just add to existing ones?
5. **Integrate** the facts into the relevant topic files with `[N p.X]`
   citations. For a new topic, create `NN_<TOPIC>.txt` and slot it into the
   numbering.
6. **Detect conflicts** with existing current documents; resolve by rule or ask.
7. **Update `01`** (new source entry with its `File:` line + any new conflicts)
   and **`00`** (registry line, routing table, topic → source map, dates).
8. **Check** (below).

---

## Check (closes every mode)

```bash
python "<skill-dir>/scripts/coverage_check.py" <distilled-folder> --work <work-dir>
python "<skill-dir>/scripts/measure_tokens.py" <distilled-folder>
```

`coverage_check.py` compares the distilled set with what was extracted in this
session. Each FAIL names the file and what is missing:

| FAIL | What to do |
|---|---|
| `registry` | the source has no `[N]` entry with a `File:` line naming it: add it (with the sub-path when two files share a name) |
| `citations` | a cited id is not in the registry, or a current source is cited nowhere: fix the id, or integrate the source |
| `visual pages` | a scanned page, figure page or DOCX figure is not cited by place: read it, capture it, cite `[N p.X]` / `[N fig.K]` |
| `tokens` | an identifier, route or number of a source is nowhere in the output: add the missing spec, with its citation |

A token that really is not a specification (a page footer number, a phone
number in a letterhead) is listed with the reason under "Intentionally dropped"
in `01`: the choice stays visible instead of silent. Do not use that list to
make a real omission pass.

`WARN` lines do not fail the check, but read them: a citation without a page
on a paged source, a file that was not extracted, and tokens found only in
`00`/`01` and in no topic file. The last one is how a value left stale by an
update shows up (the new number sits in "Key changes" while the topic file
still carries the old one).

Rerun until it prints `RESULT: PASS`, then tell the user the result and its
limits: the check matches text, it does not understand it. It cannot see a rule
whose meaning changed in rewriting, a figure described wrongly, or a source
that was never extracted (`error` / `unsupported` files are listed as
warnings). Re-read the densest topic file against its source before calling
the work done.

`measure_tokens.py` prints an estimate per file and flags what is over budget:
write the numbers in the routing table of `00`, split a topic that outgrew its
budget, and move detail out of `00` when `00` itself is flagged.

---

## Conflict resolution (used by all modes)

When two sources disagree about the same thing, you must not silently pick a
side. Classify the conflict:

**A. Resolvable by an existing rule.** Common rules:
- Newer revision of the same document line wins.
- A dedicated/authoritative document wins for its area (e.g. an API/identity
  document wins for API routes even over a broader design doc).
- An explicit "this supersedes X" statement in a document.

If a rule applies, **apply it and record it**: add a row to the conflicts table
(`ID | theme | docs in conflict | decision + why`) and, if it is a general
principle, a line in the precedence rules. Cite the winner in the spec.

**B. Genuinely ambiguous — ASK.** No rule decides it, and the choice changes the
spec. Stop and ask the user with `AskUserQuestion`. Frame it concretely:

- State the theme and where each document stands, quoting the conflicting values.
- Offer the realistic resolutions as options. Typical options:
  - "Document A wins (value X)"
  - "Document B wins (value Y)"
  - "Both coexist / both are valid in different contexts"
  - "Leave unresolved, mark as pending team confirmation"
- Record the user's choice in the conflicts table with the rationale, and apply
  it to the spec with the appropriate citation.

**C. Unresolvable now.** Neither a rule nor the user can settle it (e.g. "the
backend team must confirm the route suffix"), or the user cannot be asked in
this run. Record it in the table as **pending** with both values and both
sources, state the working hypothesis the specs will assume meanwhile, and flag
it so it is easy to find later.

The conflicts table is the permanent record of every disagreement and its
resolution — it is one of the most valuable parts of the distilled output.
