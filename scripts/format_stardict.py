#!/usr/bin/env python3
"""Format converter: Tabfile -> StarDict (.ifo/.idx/.dict/.syn), stdlib only."""

from __future__ import annotations

import argparse
import datetime as dt
import shutil
import struct
import subprocess
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

IFO_TEMPLATE = """StarDict's dict ifo file
version=2.4.2
bookname={bookname}
wordcount={wordcount}
idxfilesize={idxfilesize}
sametypesequence=h
description={description}
date={date}
"""


def read_tabfile(path: Path) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    seen: set[str] = set()
    word: str | None = None
    parts: list[str] = []

    def flush() -> None:
        nonlocal word, parts
        if word is not None and word not in seen:
            seen.add(word)
            if len(parts) > 1:
                parts.insert(-1, "")
            entries.append((word, "\n".join(parts)))
        word, parts = None, []

    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        head, sep, rest = line.partition("\t")
        if sep and head.strip():
            flush()
            word = head.strip()
            parts = [rest.strip()]
        elif word is not None and line.strip():
            # continuation line of a multi-line definition; skip source blank lines
            parts.append(line.strip())
    flush()
    # StarDict requires byte-order sorting of headwords.
    entries.sort(key=lambda pair: pair[0].encode("utf-8"))
    return entries


def try_dictzip(dict_path: Path) -> bool:
    """Compress .dict to dictzip (.dict.dz) when a compressor is available."""
    try:
        import idzip  # type: ignore

        with idzip.open(str(dict_path) + ".dz", "wb") as handle:
            handle.write(dict_path.read_bytes())
        return True
    except Exception:  # noqa: BLE001 - optional dependency
        pass
    command = shutil.which("dictzip")
    if not command:
        return False
    try:
        subprocess.run(
            [command, str(dict_path)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=300,
        )
    except (subprocess.SubprocessError, OSError):
        return False
    return (dict_path.with_name(dict_path.name + ".dz")).is_file()


def write_stardict(
    entries: list[tuple[str, str]], target: Path, args: argparse.Namespace
) -> dict:
    target.parent.mkdir(parents=True, exist_ok=True)
    idx_parts: list[bytes] = []
    dict_parts: list[bytes] = []
    offset = 0
    for word, definition in entries:
        definition_bytes = definition.encode("utf-8")
        idx_parts.append(
            word.encode("utf-8")
            + b"\x00"
            + struct.pack(">II", offset, len(definition_bytes))
        )
        dict_parts.append(definition_bytes)
        offset += len(definition_bytes)
    idx_bytes = b"".join(idx_parts)
    dict_bytes = b"".join(dict_parts)

    # Append extensions explicitly: with_suffix() truncates names with dots.
    idx_path = Path(str(target) + ".idx")
    dict_path = Path(str(target) + ".dict")
    ifo_path = Path(str(target) + ".ifo")
    syn_path = Path(str(target) + ".syn")
    idx_path.write_bytes(idx_bytes)
    dict_path.write_bytes(dict_bytes)
    # An empty .syn is valid and keeps packaging scripts simple.
    syn_path.write_bytes(b"")

    compressed = args.no_dictzip is False and try_dictzip(dict_path)
    if compressed:
        dict_path.unlink(missing_ok=True)

    parts = ["SKELL concordance examples"]
    if args.version:
        parts.append(f"version {args.version}")
    parts.append("Source: Sketch Engine SKELL")
    parts.append(
        "Citation: Vít Baisa and Vít Suchomel (2014), "
        "SkELL: Web Interface for English Language Learning"
    )
    parts.append(f"WordNet {args.wordnet_version} lemma list ({args.preset})")
    parts.append(
        "WordNet 3.1: Copyright 2011 by Princeton University. All rights reserved"
    )
    parts.append(
        "SKELL provides lookup rather than an export/redistribution license; "
        "personal offline use only"
    )
    description = " | ".join(parts)
    ifo_path.write_text(
        IFO_TEMPLATE.format(
            bookname=args.name,
            wordcount=len(entries),
            idxfilesize=len(idx_bytes),
            description=description.replace("\n", " "),
            date=dt.date.today().isoformat(),
        ),
        encoding="utf-8",
        newline="\n",
    )

    return {"idx_bytes": len(idx_bytes), "dict_bytes": len(dict_bytes)}


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("input", help="Tabfile input")
    parser.add_argument("output", help="output basename, e.g. dist/skell-stardict")
    parser.add_argument("--name", default="SkELL", help="StarDict bookname")
    parser.add_argument("--version", default="", help="dictionary version, e.g. w20844")
    parser.add_argument("--wordnet-version", default="unknown")
    parser.add_argument("--preset", default="core")
    parser.add_argument("--no-dictzip", action="store_true")
    args = parser.parse_args()

    tabfile = Path(args.input)
    if not tabfile.is_file():
        raise SystemExit(f"Tabfile not found: {tabfile}")
    entries = read_tabfile(tabfile)
    if not entries:
        raise SystemExit(f"no entries in {tabfile}")
    info = write_stardict(entries, Path(args.output), args)
    print(
        f"stardict: {len(entries):,} headwords, idx={info['idx_bytes']:,}B "
        f"dict={info['dict_bytes']:,}B"
    )


if __name__ == "__main__":
    main()
