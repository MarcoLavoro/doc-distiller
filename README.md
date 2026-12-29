<p align="center"><img src=".github/banner.svg" alt="doc-distiller: From PDF, Word, Excel and images to specs with their sources" width="100%"></p>

<p align="right"><b>English</b> · <a href="README.it.md">Italiano</a></p>

# doc-distiller

**From a folder of documents to a few text files an AI can read quickly.** PDFs (scanned ones too), Word, Excel and images become specs split by topic. Every fact carries its source and page.

## Why

Making Claude re-read ten PDFs for every question is expensive, and a summary loses exactly the details you need. Here the **repetition** goes, not the specs: fields, allowed values, limits and edge cases all stay.

```mermaid
flowchart LR
    A[PDF, Word, Excel, images] --> B[Local extraction]
    B --> C[One file per topic, with sources]
    C --> D{Coverage check}
    D -- something missing --> C
    D -- PASS --> E[Ready to use]
```

## The result

```text
2.2 Limits
    - rate limit: 45 requests per minute per api_key [1 p.1]
    - session_ttl_minutes = 30 (idle sessions expire after that) [1 p.1]
    - payloads above 512 KB are rejected with error BOOKING_TOO_LARGE [1 p.1]
```

`[1 p.1]` means "document 1, page 1": anyone in doubt can open that page and check.

```text
SOURCES_CURRENT/      the documents in force
SOURCES_OBSOLETE/     superseded versions, never deleted
distilled/
├── 00_INDEX.txt              always read: says which file to open
├── 01_SOURCES_CONFLICTS.txt  sources, contradictions and how they were settled
└── 02_API.txt, 03_…          one file per topic
```

## The check

A script compares the result with the originals. On a 3-page test document:

```text
coverage_check: 1 extracted source(s), 1 registry entr(ies), 1 id(s) cited, 0 visual page(s)/figure(s), 17 token(s) checked
RESULT: PASS — nothing the check can see was dropped. It does not read meaning:
prose rules and figure descriptions are still yours to verify.
```

If a source, an identifier, a path or a number is missing, the check fails and Claude fixes it. If two documents contradict each other and there's no clear rule, it **asks you** and records the decision.

## Installation

The commands are the same on Windows (PowerShell), macOS and Linux:

```bash
git clone https://github.com/MarcoLavoro/doc-distiller "$HOME/.claude/skills/doc-distiller"
```

Then open a new Claude Code session. To have it in one project only, use `.claude/skills/` inside the project instead of `$HOME/.claude/skills/`.

To update it: `git -C "$HOME/.claude/skills/doc-distiller" pull`. The folder must keep the name `doc-distiller`.

> [!NOTE]
> The skill's instructions are in English; the files it writes follow the language of your documents.

Then install only the libraries for the formats you need. For PDF, Word and Excel:

```bash
pip install pymupdf python-docx openpyxl
```

The full list is in [`scripts/requirements.txt`](scripts/requirements.txt).

## How to use it

Point it at the folder and ask:

- "distill this documentation into specs"
- "this document has a new version, update the set"
- "add this file to the specs"
- "write the instructions for an AI to build the project"

It's not meant for a quick summary of a single document.

## Tests

**The request:** condense a small set of made-up documents that contradict each other in one place and have a formula with no value.

| What Claude did | Without the skill | With the skill |
|---|---|---|
| Kept all 9 facts that were checked | 3 out of 3 | 3 out of 3 |
| Reported the contradiction between two documents | 3 out of 3 | 3 out of 3 |
| Didn't make up the missing value | 3 out of 3 | 3 out of 3 |
| Put the source next to each fact | 0 out of 3 | **3 out of 3** (37–42 citations) |

On a set this small, Claude lost nothing even without the skill. The difference is being able to check: with the skill every fact says where it comes from, without it there is one source line per file. The result is also longer: 6–8 thousand characters instead of about 4 thousand. Large sets, where losing facts is more likely, were not tested.

**The extraction script** read PDF, Word and Excel files, and flagged diagrams, pictures, tracked changes and formulas with no value.

**Does it start by itself?** 3 times out of 3.

**What it costs:** about 25% more per request.

> [!NOTE]
> These tests are small on purpose, so as not to burn tokens: 3 runs with the skill and 3 without for each case, with Sonnet, on made-up projects and requests in Italian. They are a hint, not proof. The scores came from an automatic judge and were then checked against the answers and the files. Claude had no terminal in these runs, so the script was tested separately. Run on 29 December 2026 with Claude Code 2.1.358 on Windows.

## What's inside

| File | What it's for |
|---|---|
| [`SKILL.md`](SKILL.md) | The principles and the workflow |
| [`scripts/extract_text.py`](scripts/extract_text.py) | Extracts the text and flags scanned pages and figures |
| [`scripts/coverage_check.py`](scripts/coverage_check.py) | Checks that nothing is missing |
| [`scripts/measure_tokens.py`](scripts/measure_tokens.py) | Estimates the weight of each file |
| [`references/`](references) | File format, updates, extraction, build instructions |

## Requirements and limits

- Python 3.9 or later. Extraction runs on your computer, with no external services. The text and pages Claude reads do go through the model, as in any session.
- `pymupdf` is licensed under AGPL-3.0 or commercially: check that it suits your case.
- The `_extracted/` folder holds the plain text: keep it out of git, and delete it if the documents are confidential.
- The check sees identifiers and numbers, not the meaning of sentences: a read-through is still worth it.
- Tested on Windows, not yet on macOS or Linux.

## The other skills

| Skill | What it does |
|---|---|
| [`cleanup-discipline`](https://github.com/MarcoLavoro/cleanup-discipline) | End-of-task cleanup and a secret check on commits |
| [`precision`](https://github.com/MarcoLavoro/precision) | A source for every fact, no "it works" without running it |
| [`project-mapper`](https://github.com/MarcoLavoro/project-mapper) | Uses and updates the map of a project |
| [`project-mapper-setup`](https://github.com/MarcoLavoro/project-mapper-setup) | Creates the map of a project |
| [`unity-project-mapper`](https://github.com/MarcoLavoro/unity-project-mapper) | Uses and updates the map of a Unity project |
| [`unity-project-mapper-setup`](https://github.com/MarcoLavoro/unity-project-mapper-setup) | Creates the map of a Unity project |
| [`workflow-audit`](https://github.com/MarcoLavoro/workflow-audit) | Measures where the tokens go in your sessions |
| [`workflow-principles`](https://github.com/MarcoLavoro/workflow-principles) | Twelve rules for setting up your work |

## License

Copyright (c) 2026 MarcoLavoro. [PolyForm Strict 1.0.0](LICENSE.md): you may use the skill for noncommercial purposes. You may not redistribute it, modify it or create derivative works.
