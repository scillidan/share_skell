#!/usr/bin/env python3
"""Format converter: HTML Tabfile -> plain-text Tabfile.

Output stays `<word>TAB<meaning>`; HTML is stripped, examples numbered, KWIC
marked as [word] (or ANSI bold with --ansi, for sdcv). Applying it to its own
output is idempotent.
"""

from __future__ import annotations

import argparse
import html
import re
from pathlib import Path

TAG = re.compile(r"<[^>]+>")
META = re.compile(r'class="meta">(.*?)</div>', re.S)
BRACKET = re.compile(r"\[([^\[\]]{1,80})\]")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\x85]")  # NEL and C0 except TAB


def plain(body: str, ansi: bool) -> list[str]:
    """Extract <li> sentences and mark the KWIC term."""
    opening, closing = ("\x1b[1m", "\x1b[0m") if ansi else ("[", "]")
    sentences = []
    for raw in re.findall(r"<li>(.*?)</li>", body, flags=re.S):
        marked = raw.replace("<b>", opening).replace("</b>", closing)
        text = CONTROL.sub("", html.unescape(TAG.sub("", marked))).strip()
        if text:
            sentences.append(re.sub(r"\s+", " ", text))
    return sentences


def render(body: str, ansi: bool) -> str:
    sentences = plain(body, ansi)
    meta = META.search(body)
    citation = html.unescape(TAG.sub("", meta.group(1))).strip() if meta else ""
    if sentences:
        meaning = "  ".join(f"{i}. {s}" for i, s in enumerate(sentences, 1))
        return meaning + (f"  |  {citation}" if citation else "")
    # Already plain text (e.g. this converter's own output): keep it verbatim,
    # but restore the KWIC marker as ANSI bold when requested (idempotent).
    body = html.unescape(body).strip()
    body = re.sub(r"^(<br>\s*)+", "", body)  # leading <br>, as freedict
    text = CONTROL.sub("", TAG.sub("", body)).strip()
    if ansi:
        text = BRACKET.sub(lambda m: f"\x1b[1m{m.group(1)}\x1b[0m", text)
    return text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tabfile")
    parser.add_argument("--out", required=True, help="output Tabfile, e.g. _skell-w20844.txt")
    parser.add_argument("--ansi", action="store_true",
                        help="ANSI bold KWIC instead of [brackets], for sdcv")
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
