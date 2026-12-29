#!/usr/bin/env python3
"""
measure_tokens.py — rough read-cost of a distilled set, file by file.

Usage:
    python measure_tokens.py <distilled-folder> [--budget 2000] [--index-budget 900]
                             [--chars-per-token 3.0] [--api --model <model-id>]

The numbers are an ESTIMATE: characters divided by --chars-per-token. That is
not the tokenizer of the model that will read the files, and ASCII-box tables
tokenize worse than prose, so the default ratio is deliberately pessimistic.
Use the figures to compare files with each other and to spot one that grew, not
as an exact bill.

--api asks the Anthropic token-counting endpoint for exact counts. It is never
required and is used only when ALL of these hold, otherwise the script says why
and falls back to the estimate: the `anthropic` package is installed, an API key
is already configured in the environment, and a model id is given (--model or
the ANTHROPIC_MODEL variable; none is hard-coded because ids go stale). Note
that --api sends the text of the distilled files to that endpoint: leave it off
for documents that must not leave the machine.

Files whose name starts with 00 are loaded at every session, so they get the
tighter --index-budget. Standard library only (plus `anthropic` for --api).
Exit code: 0 within budget, 1 over budget, 2 usage.
"""
import argparse
import os
import sys


def estimate(text, chars_per_token):
    return int(len(text) / chars_per_token + 0.5)


def api_counter(model):
    """Return (function, None) or (None, reason it cannot be used)."""
    if not model:
        return None, "no model id (--model or ANTHROPIC_MODEL)"
    if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
        return None, "no API key configured in the environment"
    try:
        import anthropic
    except ImportError:
        return None, "the 'anthropic' package is not installed"
    client = anthropic.Anthropic()

    def count(text):
        result = client.messages.count_tokens(model=model, messages=[{"role": "user", "content": text}])
        return result.input_tokens

    return count, None


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="Estimate the read-cost of a distilled set.")
    ap.add_argument("folder")
    ap.add_argument("--budget", type=int, default=2000, help="per topic file (default 2000)")
    ap.add_argument("--index-budget", type=int, default=900,
                    help="for 00_* files, loaded every session (default 900)")
    ap.add_argument("--chars-per-token", type=float, default=3.0,
                    help="ratio of the estimate (default 3.0, pessimistic)")
    ap.add_argument("--api", action="store_true",
                    help="exact counts from the token-counting endpoint, if a key is already configured")
    ap.add_argument("--model", default=os.environ.get("ANTHROPIC_MODEL", ""),
                    help="model id for --api")
    args = ap.parse_args()
    if not os.path.isdir(args.folder):
        print("ERROR: not a folder: %s" % args.folder, file=sys.stderr)
        return 2
    if args.chars_per_token <= 0:
        ap.error("--chars-per-token must be positive")

    counter, method = None, "estimate (chars / %.1f)" % args.chars_per_token
    if args.api:
        counter, why = api_counter(args.model)
        if counter is None:
            print("note: --api not used: %s. Showing the estimate." % why)
        else:
            method = "exact (token-counting endpoint, model %s)" % args.model

    names = sorted(n for n in os.listdir(args.folder)
                   if n.lower().endswith((".txt", ".md")) and os.path.isfile(os.path.join(args.folder, n)))
    if not names:
        print("No .txt/.md files in %s" % args.folder)
        return 2

    rows, total, over = [], 0, 0
    for name in names:
        with open(os.path.join(args.folder, name), encoding="utf-8", errors="replace") as f:
            text = f.read()
        tokens = None
        if counter is not None:
            try:
                tokens = counter(text) if text.strip() else 0
            except Exception as e:           # network, auth, unknown model: fall back, say so
                print("note: exact count failed (%s: %s). Showing the estimate." % (type(e).__name__, e))
                counter, method = None, "estimate (chars / %.1f)" % args.chars_per_token
        if tokens is None:
            tokens = estimate(text, args.chars_per_token)
        is_index = name.startswith("00")
        limit = args.index_budget if is_index else args.budget
        flag = "OVER" if tokens > limit else ""
        over += 1 if flag else 0
        total += tokens
        rows.append((name, tokens, text.count("\n") + 1, limit, "always loaded" if is_index else "", flag))

    width = max(len(r[0]) for r in rows)
    print("method: %s" % method)
    print("%-*s  %7s  %6s  %7s  %s" % (width, "file", "tokens", "lines", "budget", ""))
    for name, tokens, n_lines, limit, note, flag in rows:
        print("%-*s  %7d  %6d  %7d  %s" % (width, name, tokens, n_lines, limit, " ".join(x for x in (note, flag) if x)))
    always = sum(r[1] for r in rows if r[4])
    print()
    print("total %d tokens; loaded every session (00_*): %d" % (total, always))
    if over:
        print("%d file(s) over budget: split the topic, or move per-file detail out of 00." % over)
    return 1 if over else 0


if __name__ == "__main__":
    sys.exit(main())
