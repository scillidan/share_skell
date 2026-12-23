#!/usr/bin/env python3
"""Convert canonical HTML Tabfile -> ANSI Tabfile for sdcv and dictd.

`<br>` becomes literal `\\n` (PyGlossary's Tabfile reader turns it into a real newline
in .dict output), so `<br><br>` above the citation stays `\\n\\n` (one blank line).
"""

from __future__ import annotations

import argparse
import html
import re
from pathlib import Path

BR = re.compile(r"<br\s*/?>", re.IGNORECASE)
OPEN_B = re.compile(r"<(?:b|strong)(?:\s[^>]*)?>", re.IGNORECASE)
CLOSE_B = re.compile(r"</(?:b|strong)>", re.IGNORECASE)
TAG = re.compile(r"</?[a-zA-Z][^>]*>")


def convert(text: str) -> str:
    text = BR.sub(lambda _: r"\n", text)
    text = OPEN_B.sub("\x1b[1m", text)
    text = CLOSE_B.sub("\x1b[22m", text)
    text = TAG.sub("", text)
    return html.unescape(text)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_file")
    parser.add_argument("output_file")
    args = parser.parse_args()
    source = Path(args.input_file)
    lines: list[str] = []
    for line in source.read_text(encoding="utf-8").splitlines():
        word, sep, meaning = line.partition("\t")
        if sep and word.strip():
            lines.append(f"{word.strip()}\t{convert(meaning)}")
    target = Path(args.output_file)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"html_to_ansi: {len(lines):,} headwords -> {target}")


if __name__ == "__main__":
    main()
