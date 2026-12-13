#!/usr/bin/env python3
"""`just gen`: generate Tabfiles (--data) or dictionaries (--dist).

  --data   write data/_skell-<version>.txt
  --dist   build skell-<version>-<format> files into dist/

Both take a Tabfile input: `<word> TAB <meaning>`, one line per headword.
`--from` selects it (default data/skell_examples.tab); `--format` selects
formats for --dist, semicolon-separated (default: all).

Version also appears in the StarDict .ifo description: it defaults to
w<headwords>; `--version` overrides it with a custom value such as 20261208.
The WordNet version actually used is read from data/wordnet-version.txt.

Pure stdlib + zipfile, so it runs on Windows and Linux. pyglossary is needed
only for dictd/yomichan/aard2; stardict and sdcv always work.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
DATA = ROOT / "data"
VERSION_FILE = DATA / "wordnet-version.txt"
FORMATS = ("stardict", "sdcv", "dictd", "yomichan", "aard2")
# Aard2Slob needs PyICU, which has no wheels on Windows; skip the 70s read.
PLATFORM_SKIP = (
    {"aard2": "pyicu unavailable on Windows"} if sys.platform == "win32" else {}
)
STAR_EXTS = (".ifo", ".idx", ".syn", ".dict", ".dict.dz")
DICTD_EXTS = (".index", ".dict", ".dict.dz")


def log(message: str) -> None:
    print(f"[gen] {message}", flush=True)


def py(script: str, *args: str) -> None:
    subprocess.run(
        [sys.executable, str(HERE / script), *args], cwd=str(ROOT), check=True
    )


def zip_into(target: Path, files: list[Path]) -> None:
    existing = [p for p in files if p.is_file()]
    if not existing:
        raise SystemExit(f"nothing to zip for {target.name}")
    # arcname is the bare filename: no directory level inside the archive.
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in existing:
            archive.write(path, arcname=path.name)
    log(f"{target.name}: {len(existing)} files, {target.stat().st_size:,} B")


def parts(stem: Path, exts: tuple[str, ...]) -> list[Path]:
    return [Path(str(stem) + ext) for ext in exts]


def check_tabfile(path: Path) -> int:
    count = 0
    first = ""
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            count += 1
            if line.strip() and not first:
                first = line
    if "\t" not in first:
        raise SystemExit(f"not a Tabfile (no TAB separator): {path}")
    return count


def plain(tab: Path, target: Path, ansi: bool = False) -> None:
    command = [str(tab), "--out", str(target)]
    if ansi:
        command.append("--ansi")
    py("format_tabfile.py", *command)


def stardict(
    tab: Path, stem: Path, name: str, version: str, wordnet_version: str
) -> None:
    py(
        "format_stardict.py",
        str(tab),
        str(stem),
        "--name",
        name,
        "--version",
        version,
        "--wordnet-version",
        wordnet_version,
        "--preset",
        "core",
    )


def pyglossary() -> str:
    # The venv's bin dir is the reliable spot: shutil.which alone misses a
    # venv that was never activated. Windows adds .exe, POSIX has no suffix.
    exe = (
        Path(sys.executable)
        .with_name("pyglossary")
        .with_suffix(".exe" if sys.platform == "win32" else "")
    )
    return str(exe) if exe.is_file() else (shutil.which("pyglossary") or "")


def convert(
    tab: Path, target: Path, write_format: str, name: str, extra: tuple[str, ...] = ()
) -> bool:
    exe = pyglossary()
    if not exe:
        return False
    result = subprocess.run(
        [
            exe,
            str(tab),
            str(target),
            "--read-format=Tabfile",
            f"--write-format={write_format}",
            f"--name={name}",
            *extra,
        ],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        # Last stderr line is the exception itself, e.g. ModuleNotFoundError.
        detail = (result.stderr.strip() or result.stdout.strip()).splitlines()
        log(
            f"WARNING: {write_format} failed: {detail[-1] if detail else result.returncode}"
        )
    return result.returncode == 0


def resolve(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


def safe_version(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-.")
    return cleaned or "w0"


def wordnet_version() -> str:
    if VERSION_FILE.is_file():
        value = VERSION_FILE.read_text(encoding="utf-8").strip()
        if value:
            return value
    return "unknown"


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--data", action="store_true", help="generate a Tabfile in data/")
    mode.add_argument("--dist", action="store_true", help="build dictionaries in dist/")
    parser.add_argument(
        "--from",
        dest="source",
        default="data/skell_examples.tab",
        help="input Tabfile (default: data/skell_examples.tab)",
    )
    parser.add_argument(
        "--format",
        default="",
        help='semicolon-separated formats for --dist, e.g. "stardict;sdcv"',
    )
    parser.add_argument(
        "--out", default="dist", help="output dir for --dist (default: dist)"
    )
    parser.add_argument("--name", default="SkELL", help="dictionary bookname")
    parser.add_argument(
        "--version",
        default="",
        help="custom version, e.g. 20261208 (default: w<headwords>)",
    )
    args = parser.parse_args()

    source = resolve(args.source)
    if not (source.is_file() and source.stat().st_size):
        raise SystemExit(f"missing Tabfile: {source} (run `just sync` first)")
    headwords = check_tabfile(source)
    version = safe_version(args.version or f"w{headwords}")
    wn_version = wordnet_version()
    plain_name = f"_skell-{version}.txt"
    prefix = f"skell-{version}"

    if args.data:
        DATA.mkdir(parents=True, exist_ok=True)
        target = DATA / plain_name
        plain(source, target)
        log(f"{target} ({headwords:,} headwords)")
        return

    fmt = (
        [f.strip().lower() for f in args.format.split(";") if f.strip()]
        if args.format
        else list(FORMATS)
    )
    unsupported = [f for f in fmt if f in PLATFORM_SKIP]
    fmt = [f for f in fmt if f not in PLATFORM_SKIP]
    unknown = [f for f in fmt if f not in FORMATS]
    if unknown:
        raise SystemExit(
            f"unknown format(s): {', '.join(unknown)} (choose from {', '.join(FORMATS)})"
        )

    log(f"version {version} | WordNet {wn_version} | {headwords:,} headwords")
    out = resolve(args.out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    pg = bool(pyglossary())
    produced: list[str] = []
    skipped: list[str] = [f for f in unsupported]
    reasons: dict[str, str] = {f: PLATFORM_SKIP[f] for f in unsupported}

    with tempfile.TemporaryDirectory(dir=ROOT) as tmpdir:
        tmp = Path(tmpdir)

        if "stardict" in fmt:
            stem = tmp / f"{prefix}-stardict"
            stardict(source, stem, args.name, version, wn_version)
            zip_into(out / f"{prefix}-stardict.zip", parts(stem, STAR_EXTS))
            produced.append(f"{prefix}-stardict.zip")

        if "sdcv" in fmt:
            ansi_tab = tmp / f"{prefix}-sdcv.tab"
            plain(source, ansi_tab, ansi=True)
            stem = tmp / f"{prefix}-sdcv"
            stardict(ansi_tab, stem, args.name, version, wn_version)
            zip_into(out / f"{prefix}-sdcv.zip", parts(stem, STAR_EXTS))
            produced.append(f"{prefix}-sdcv.zip")

        if "dictd" in fmt:
            if not pg:
                skipped.append("dictd")
            else:
                stem = tmp / f"{prefix}-dictd"
                if convert(
                    source,
                    stem,
                    "DictOrg",
                    args.name,
                    ("--write-options=dictzip=true",),
                ):
                    zip_into(out / f"{prefix}-dictd.zip", parts(stem, DICTD_EXTS))
                    produced.append(f"{prefix}-dictd.zip")
                else:
                    skipped.append("dictd")

        if "yomichan" in fmt:
            target = out / f"{prefix}-yomichan.zip"
            if not pg:
                skipped.append("yomichan")
            elif convert(source, target, "Yomichan", args.name):
                produced.append(target.name)
            else:
                skipped.append("yomichan")
                target.unlink(missing_ok=True)

        if "aard2" in fmt:
            target = out / f"{prefix}-aard2.slob"
            if not pg:
                skipped.append("aard2")
            elif convert(source, target, "Aard2Slob", args.name):
                produced.append(target.name)
            else:
                skipped.append("aard2")
                target.unlink(missing_ok=True)

    plain(source, out / plain_name)
    produced.append(plain_name)

    log(f"-> {out}")
    for item in produced:
        log(f"  {item}")
    if skipped:
        for name in skipped:
            if name in reasons:
                log(f"  SKIPPED ({name}): {reasons[name]}")
            elif not pg:
                log(f"  SKIPPED (pyglossary missing): {name}")
            else:
                log(f"  SKIPPED (conversion failed): {name}")


if __name__ == "__main__":
    main()
