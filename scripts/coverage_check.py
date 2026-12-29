#!/usr/bin/env python3
"""
coverage_check.py — mechanical check that a distilled set still covers its sources.

Usage:
    python coverage_check.py <distilled-folder> --work <work-dir> [--json]

<work-dir> is the folder extract_text.py wrote (it holds _manifest.json and the
extracted .txt files). Run it after every distill, update and add, on the
sources extracted in that session.

What it proves (FAIL = exit 1):
  1. every extracted source is in the registry: an entry "[N] ..." in the
     sources file (01_*) followed by a line "File: <path>" naming it;
  2. every [N] cited in a topic file exists in the registry, and every current
     (not superseded) [N] is cited at least once;
  3. every page the extractor flagged as visual (scanned page, figure page) is
     cited by page, "[N p.X]"; every DOCX figure is cited "[N fig.K]";
  4. every identifier, route and number found in the text of a current source
     appears somewhere in the distilled set. A token dropped on purpose passes
     once it is listed, with the reason, under "Intentionally dropped" in 01.

It also WARNS (exit code unchanged) about page-less citations of paged sources
and about tokens that appear only in 00/01 and in no topic file: after an
update that is where a value left stale in a topic file shows up.

What it does NOT prove: that prose rules kept their meaning, that a figure was
described correctly, that single-digit values and words survived. Tokens are
matched as text, not understood. Treat a PASS as "nothing obviously dropped",
not as "identical content".

Exit code: 0 pass, 1 at least one FAIL, 2 usage or missing input.
Standard library only. Python 3.9+.
"""
import argparse
import json
import os
import re
import sys

ENTRY_RE = re.compile(r"^\s*\[(\d+)\]\s*(.*)$")
FILE_RE = re.compile(r"^\s*File\s*:\s*(.+?)\s*$", re.I)
SUPERSEDED_RE = re.compile(
    r"\b(superseded|obsolete|obsoleto|obsoleta|superato|superata|sostituito da|sostituita da)\b", re.I)
OBSOLETE_SUFFIX_RE = re.compile(r"\s*\[(?:OBSOLETO|OBSOLETE)[^\]]*\]", re.I)
# [7]  [7 p.3]  [7 p.3-5]  [7 §4.2]  [7 p.3 §4.2]  [7 sheet:Plans]  [7 fig.2]
# "pag." is read as an alias of "p." so sets written before the single form still check.
CITE_RE = re.compile(r"(?<![\w\]])\[(\d+)((?:\s+(?:pp?\.|pag\.|§|sheet:|fig\.)[^\]\[]*)?)\]")
PAGE_RE = re.compile(r"(?:pp?\.|pag\.)\s*(\d+)(?:\s*[-–]\s*(\d+))?", re.I)
FIG_RE = re.compile(r"fig\.\s*(\d+)", re.I)
PAGE_MARK_RE = re.compile(r"^===== PAGE (\d+) =====$")

ROUTE_RE = re.compile(r"(?<![\w.])/(?:[A-Za-z0-9_\-.~{}:*]+/)+[A-Za-z0-9_\-.~{}:*]+")
IDENT_RES = [
    re.compile(r"\b[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+\b"),      # snake_case, SCREAMING_SNAKE
    re.compile(r"\b[a-z]+[0-9]*[A-Z][A-Za-z0-9]*\b"),                # camelCase
    re.compile(r"\b(?:[A-Z][a-z0-9]+){2,}\b"),                       # PascalCase
    re.compile(r"\b[A-Z]{1,5}-\d{1,6}\b"),                           # codes: MW-7731
]
UNIT = r"(?:%|ms|s|sec|min|h|kb|mb|gb|px|fps|hz|eur|usd|€|\$|days?|giorni|ore|minuti|secondi|requests?|richieste)"
NUM_UNIT_RE = re.compile(r"(?<![\w.,/\-])(\d+(?:[.,]\d+)?)\s?" + UNIT + r"(?![A-Za-z])", re.I)
NUM_RE = re.compile(r"(?<![\w.,/\-:])(\d+(?:[.,]\d+)?)(?![\w/\-:]|[.,]\d)")
YEAR_RE = re.compile(r"^(19|20)\d\d$")


def read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def norm_path(p):
    p = OBSOLETE_SUFFIX_RE.sub("", p.replace("\\", "/").strip().strip('"\'`'))
    return re.sub(r"\s+", " ", p).lower()


def load_distilled(folder):
    index, sources, topics = [], [], []
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if not os.path.isfile(path) or not name.lower().endswith((".txt", ".md")):
            continue
        if re.match(r"^00[_\-. ]", name):
            index.append(path)
        elif re.match(r"^01[_\-. ]", name):
            sources.append(path)
        elif re.match(r"^\d\d[_\-. ]", name):
            topics.append(path)
    return index, sources, topics


def parse_registry(paths):
    """{id: {"title", "files": [...], "superseded": bool}} from the sources file."""
    registry, current, in_list = {}, None, False
    for path in paths:
        for line in read(path).splitlines():
            m = ENTRY_RE.match(line)
            if m and not CITE_ONLY_LINE.match(line):
                n = int(m.group(1))
                current = registry.setdefault(n, {"title": m.group(2).strip(), "files": [], "superseded": False})
                if SUPERSEDED_RE.search(m.group(2)):
                    current["superseded"] = True
                continue
            if current is None:
                continue
            if re.match(r"^\s*\d+\.\d+\s+\S", line) or re.match(r"^={5,}", line):
                current = None            # next numbered block (1.2 Resolved conflicts ...) ends the entry
                continue
            f = FILE_RE.match(line)
            if f:
                current["files"].append(norm_path(f.group(1)))
            elif SUPERSEDED_RE.search(line) and "supersedes" not in line.lower():
                current["superseded"] = True
    return registry


# A table row such as "I1 | theme | [7]: ... ; [8]: ..." never starts with "[N]", so entry
# detection is safe; this guards the rare prose line that is only citations.
CITE_ONLY_LINE = re.compile(r"^\s*(?:\[\d+[^\]]*\]\s*[/,;]?\s*)+$")


def match_source(rec, registry):
    """Registry ids whose File: line names this manifest source.

    Strongest evidence wins: the File: path is the tail of the real path, then
    it agrees with the relative path, then only the file name agrees. When a
    new version kept the name of the one it replaces, both entries match: the
    current one is the source on disk, so it is preferred."""
    rel = norm_path(rec.get("rel", ""))
    full = norm_path(rec.get("file", ""))
    base = rel.rsplit("/", 1)[-1]
    tiers = ([], [], [])
    for n, entry in registry.items():
        for f in entry["files"]:
            if full == f or full.endswith("/" + f):
                tiers[0].append(n)
            elif f == rel or f.endswith("/" + rel):
                tiers[1].append(n)
            elif f.rsplit("/", 1)[-1] == base:
                tiers[2].append(n)
    for tier in tiers:
        ids = sorted(set(tier))
        if len(ids) > 1:
            current = [n for n in ids if not registry[n]["superseded"]]
            if len(current) == 1:
                return current
        if ids:
            return ids
    return []


def tokens_of(text):
    """{token: (kind, first page or None)} for the hard facts of an extracted text."""
    found, page = {}, None
    for line in text.splitlines():
        m = PAGE_MARK_RE.match(line.strip())
        if m:
            page = int(m.group(1))
            continue
        if line.startswith(("=====", "--- TABLE", "--- END TABLE", "[FIGURE", "[FIGURES", "[NO TEXT", "[LITTLE")):
            continue
        for m in ROUTE_RE.finditer(line):
            tok = m.group(0).rstrip(".,;:)")
            if tok.count("/") >= 2:
                found.setdefault(tok, ("route", page))
        for rx in IDENT_RES:
            for m in rx.finditer(line):
                found.setdefault(m.group(0), ("identifier", page))
        stripped = line.lstrip()
        lead = re.match(r"^\d+(?:[.,]\d+)*[.)]?\s", stripped)     # "1.2 Limits": a heading number
        body = stripped[lead.end():] if lead else stripped
        numbers = set(m.group(1) for m in NUM_UNIT_RE.finditer(body))
        for m in NUM_RE.finditer(body):
            num = m.group(1)
            if "." in num or "," in num or (len(num) >= 3 and not YEAR_RE.match(num)):
                numbers.add(num)
        for num in numbers:
            found.setdefault(num, ("number", page))
    return found


def number_present(num, corpus):
    variants = {num, num.replace(",", "."), num.replace(".", ",")}
    for v in variants:
        if re.search(r"(?<![\d.,])" + re.escape(v) + r"(?!\d|[.,]\d)", corpus):
            return True
    return False


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="Check that a distilled set covers its extracted sources.")
    ap.add_argument("distilled", help="folder holding 00_*, 01_* and the topic files")
    ap.add_argument("--work", required=True, help="work dir written by extract_text.py (holds _manifest.json)")
    ap.add_argument("--json", action="store_true", help="print the result as JSON")
    args = ap.parse_args()

    manifest_path = os.path.join(args.work, "_manifest.json")
    if not os.path.isdir(args.distilled) or not os.path.isfile(manifest_path):
        print("ERROR: need a distilled folder and a work dir with _manifest.json "
              "(run extract_text.py first).", file=sys.stderr)
        return 2
    with open(manifest_path, encoding="utf-8") as f:
        manifest = json.load(f)
    index, sources, topics = load_distilled(args.distilled)
    fails, warns, info = [], [], []
    if not sources:
        fails.append({"check": "registry", "detail": "no sources file (01_*) in %s" % args.distilled})
    if not topics:
        fails.append({"check": "citations", "detail": "no topic files (02_*, 03_* ...) in %s" % args.distilled})
    registry = parse_registry(sources)
    topic_text = {p: read(p) for p in topics}
    corpus = "\n".join(read(p) for p in index + sources + topics)
    topic_corpus = "\n".join(topic_text.values())

    # -- citations found in the topic files
    cited_ids, cited_pages, cited_figs, bare = set(), {}, {}, {}
    for path, text in topic_text.items():
        for m in CITE_RE.finditer(text):
            n, tail = int(m.group(1)), m.group(2) or ""
            cited_ids.add(n)
            pages = cited_pages.setdefault(n, set())
            had_locator = bool(tail.strip())
            for pm in PAGE_RE.finditer(tail):
                a = int(pm.group(1))
                b = int(pm.group(2)) if pm.group(2) else a
                pages.update(range(a, min(b, a + 500) + 1))
            for fm in FIG_RE.finditer(tail):
                cited_figs.setdefault(n, set()).add(int(fm.group(1)))
            if not had_locator:
                bare[n] = bare.get(n, 0) + 1

    # 2. cited ids exist; current ids are cited
    for n in sorted(cited_ids - set(registry)):
        fails.append({"check": "citations", "detail": "[%d] is cited but is not in the registry" % n})
    for n in sorted(registry):
        if n not in cited_ids:
            if registry[n]["superseded"]:
                info.append("[%d] superseded and not cited (fine)" % n)
            else:
                fails.append({"check": "citations",
                              "detail": "[%d] %s is current but no topic file cites it"
                                        % (n, registry[n]["title"][:60])})

    # 1, 3, 4. per extracted source
    checked_tokens = missing_tokens = visual_total = 0
    for key in sorted(manifest.get("sources", {})):
        rec = manifest["sources"][key]
        label = rec.get("rel") or rec.get("file") or key
        if rec.get("status") in ("error", "unsupported"):
            warns.append("%s: not extracted (%s) — its content is outside this check" % (label, rec.get("status")))
        ids = match_source(rec, registry)
        if not ids:
            fails.append({"check": "registry",
                          "detail": "%s is not in the registry (no 'File:' line under an [N] entry names it)" % label})
            continue
        if len(ids) > 1:
            fails.append({"check": "registry",
                          "detail": "%s matches several registry entries %s: write the sub-path in 'File:'"
                                    % (label, ids)})
            continue
        n = ids[0]
        entry = registry[n]
        visual = sorted(set(rec.get("scanned_pages") or []) | set(rec.get("figure_pages") or []))
        if not entry["superseded"]:
            visual_total += len(visual)
            have = cited_pages.get(n, set())
            miss = [p for p in visual if p not in have]
            if miss:
                fails.append({"check": "visual pages",
                              "detail": "%s [%d]: page(s) %s hold scanned or figure content but no "
                                        "citation [%d p.X] points at them" % (label, n, miss, n)})
            n_fig = rec.get("figures") if isinstance(rec.get("figures"), int) else 0
            if n_fig and "pages" not in rec:
                visual_total += n_fig
                miss_f = [k for k in range(1, n_fig + 1) if k not in cited_figs.get(n, set())]
                if miss_f:
                    fails.append({"check": "visual pages",
                                  "detail": "%s [%d]: figure(s) %s are not cited as [%d fig.K]"
                                            % (label, n, miss_f, n)})
            if (rec.get("pages") or 0) > 1 and bare.get(n):
                warns.append("%s [%d]: %d citation(s) without a page or section" % (label, n, bare[n]))
        if entry["superseded"]:
            info.append("%s [%d] superseded: tokens not checked" % (label, n))
            continue
        out = rec.get("out")
        if not out:
            continue
        if not os.path.isfile(out):
            out = os.path.join(args.work, os.path.basename(out))
        if not os.path.isfile(out):
            warns.append("%s: extracted text not found, tokens not checked" % label)
            continue
        missing, outside = [], []
        for tok, (kind, page) in sorted(tokens_of(read(out)).items()):
            checked_tokens += 1
            present = number_present(tok, corpus) if kind == "number" else (tok in corpus)
            if not present:
                missing.append((kind, tok, page))
                continue
            in_topic = number_present(tok, topic_corpus) if kind == "number" else (tok in topic_corpus)
            if not in_topic:
                outside.append((tok, page))
        if outside:
            shown = ", ".join("%s%s" % (t, " (p.%d)" % p if p else "") for t, p in outside[:20])
            more = "" if len(outside) <= 20 else " ... and %d more" % (len(outside) - 20)
            warns.append("%s [%d]: %d token(s) are only in 00/01, in no topic file: %s%s. Fine for metadata "
                         "or dropped items; a spec value belongs in a topic file (after an update, look for "
                         "a stale value there)." % (label, n, len(outside), shown, more))
        if missing:
            missing_tokens += len(missing)
            shown = ", ".join("%s%s" % (t, " (p.%d)" % p if p else "") for _k, t, p in missing[:40])
            more = "" if len(missing) <= 40 else " ... and %d more" % (len(missing) - 40)
            fails.append({"check": "tokens",
                          "detail": "%s [%d]: %d identifier/route/number(s) not found in the distilled "
                                    "set: %s%s" % (label, n, len(missing), shown, more)})

    result = {"pass": not fails, "fails": fails, "warnings": warns, "info": info,
              "stats": {"sources_extracted": len(manifest.get("sources", {})),
                        "registry_entries": len(registry), "ids_cited": len(cited_ids),
                        "visual_pages_or_figures": visual_total,
                        "tokens_checked": checked_tokens, "tokens_missing": missing_tokens}}
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        s = result["stats"]
        print("coverage_check: %d extracted source(s), %d registry entr(ies), %d id(s) cited, "
              "%d visual page(s)/figure(s), %d token(s) checked"
              % (s["sources_extracted"], s["registry_entries"], s["ids_cited"],
                 s["visual_pages_or_figures"], s["tokens_checked"]))
        for f in fails:
            print("FAIL  [%s] %s" % (f["check"], f["detail"]))
        for w in warns:
            print("WARN  %s" % w)
        for i in info:
            print("info  %s" % i)
        if fails:
            print("RESULT: FAIL (%d). Fix the distilled files, or list a deliberately dropped token "
                  "under 'Intentionally dropped' in 01 with the reason, then run again." % len(fails))
        else:
            print("RESULT: PASS — nothing the check can see was dropped. It does not read meaning: "
                  "prose rules and figure descriptions are still yours to verify.")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
