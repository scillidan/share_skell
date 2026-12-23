#!/usr/bin/env python3
"""Format source Tabfile -> canonical HTML Tabfile (.txt) for all dictionary formats.

Output stays `<word>TAB<meaning>` (one line per headword, plain-text file) with only
standard `<b>` and `<br>` tags: single `<br>` between lines and `<br><br>` above the
trailing license/citation line. Converts directly to StarDict or feeds html_to_ansi.py.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

BR = re.compile(r"<br\s*/?>", re.IGNORECASE)
OPEN_B = re.compile(r"<b(?:\s[^>]*)?>", re.IGNORECASE)
CLOSE_B = re.compile(r"</b\s*>", re.IGNORECASE)
OTHER_TAG = re.compile(r"<(?!/?b>|br>)[^>]+>")


def format_body(body: str) -> str:
    text = OPEN_B.sub("<b>", BR.sub("<br>", body))
    text = CLOSE_B.sub("</b>", text)
    text = OTHER_TAG.sub("", text)
    parts = [part.strip() for part in text.split("<br>") if part.strip()]
    if len(parts) > 1:
        # Exactly one blank line above the trailing license/citation line.
        return "<br>".join(parts[:-1]) + "<br><br>" + parts[-1]
    return parts[0] if parts else ""


def read_entries(path: Path) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    word: str | None = None
    chunks: list[str] = []

    def flush() -> None:
        nonlocal word, chunks
        if word is not None:
            meaning = format_body("<br>".join(chunks))
            if meaning:
                entries.append((word, meaning))
        word, chunks = None, []

    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        head, sep, rest = line.partition("\t")
        if sep and head.strip():
            flush()
            word, chunks = head.strip(), [rest]
        elif word is not None and line.strip():
            chunks.append(line.strip())
    flush()
    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", help="source Tabfile")
    parser.add_argument("output", help="canonical HTML Tabfile (.txt)")
    args = parser.parse_args()

    source = Path(args.input)
    if not source.is_file():
        raise SystemExit(f"Tabfile not found: {source}")
    entries = read_entries(source)
    if not entries:
        raise SystemExit(f"no entries in {source}")
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        "".join(f"{word}\t{meaning}\n" for word, meaning in entries),
        encoding="utf-8",
        newline="\n",
    )
    print(f"data_format: {len(entries):,} headwords -> {target}")


if __name__ == "__main__":
    main()
