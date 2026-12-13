#!/usr/bin/env python3
"""Format converter: HTML Tabfile -> plain-text Tabfile.

Output stays `<word>TAB<meaning>`. The HTML body uses only `<b>` (KWIC term)
and `<br>` (line break); everything else is stripped. `--ansi` turns the KWIC
`<b>` into ANSI bold for sdcv. Applying it to its own output is idempotent.
"""

from __future__ import annotations

import argparse
import html
import re
from pathlib import Path

TAG = re.compile(r"<[^>]+>")
BR = re.compile(r"<br\s*/?>", re.I)
CONTROL = re.compile(
    r"[\x00-\x08\x0b-\x1a\x1c-\x1f\x7f\x85]"
)  # C0 (not TAB/LF/ESC) + NEL


def render(body: str, ansi: bool) -> str:
    opening, closing = ("\x1b[1m", "\x1b[0m") if ansi else ("", "")
    text = BR.sub("\n", body)
    text = text.replace("<b>", opening).replace("</b>", closing)
    text = CONTROL.sub("", html.unescape(TAG.sub("", text)))
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.split("\n")]
    return "\n".join(lines).strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tabfile")
    parser.add_argument(
        "--out", required=True, help="output Tabfile, e.g. _skell-w20844.txt"
    )
    parser.add_argument(
        "--ansi",
        action="store_true",
        help="ANSI bold KWIC instead of plain text, for sdcv",
    )
    args = parser.parse_args()

    lines: list[str] = []
    for line in Path(args.tabfile).read_text(encoding="utf-8").splitlines():
        headword, sep, body = line.partition("\t")
        if not sep or not headword:
            continue
        meaning = render(body, args.ansi)
        if meaning:
            lines.append(f"{headword}\t{meaning}")

    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"tabfile: {len(lines):,} headwords -> {args.out}")


if __name__ == "__main__":
    main()
