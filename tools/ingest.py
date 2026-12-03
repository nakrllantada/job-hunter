#!/usr/bin/env python3
"""Merge collected job listings into data/external/<source>.json (de-duplicated by URL).

Usage:
    python3 tools/ingest.py jobstreet            # reads JSON from the clipboard (macOS pbpaste)
    python3 tools/ingest.py jobstreet jobs.json  # reads a file
    cat jobs.json | python3 tools/ingest.py jobstreet -

Run a collector from collectors/ in your browser's DevTools console first; it copies the JSON to the clipboard.
By default the new list REPLACES entries older than this run only for URLs it returns; existing entries are kept.
Use --replace to overwrite the whole source file instead.
"""
import json, re, subprocess, sys
from pathlib import Path

args = [a for a in sys.argv[1:] if a != "--replace"]
replace = "--replace" in sys.argv
if not args:
    sys.exit(__doc__)
source = re.sub(r"[^a-z0-9_-]", "", args[0].lower())
if len(args) > 1 and args[1] != "-":
    raw = Path(args[1]).read_text()
elif len(args) > 1:
    raw = sys.stdin.read()
else:
    raw = subprocess.run(["pbpaste"], capture_output=True, text=True).stdout  # on Linux use: xclip -o  (pipe with "-")
new = [j for j in json.loads(raw) if j.get("title") and str(j.get("url", "")).startswith("http")]
path = Path(__file__).resolve().parent.parent / "data" / "external" / f"{source}.json"
path.parent.mkdir(parents=True, exist_ok=True)
old = [] if replace or not path.exists() else json.loads(path.read_text())
merged = {j["url"]: j for j in old}
added = sum(1 for j in new if j["url"] not in merged)
merged.update({j["url"]: j for j in new})
path.write_text(json.dumps(list(merged.values()), indent=1, ensure_ascii=False))
print(f"{source}: {added} new, {len(merged)} total -> {path}")
