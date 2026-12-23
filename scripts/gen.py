#!/usr/bin/env python3
"""`just gen`: generate Tabfiles (--data) or dictionaries (--dist).

  --data   write canonical HTML Tabfile data/_skell-<version>.txt (release .txt)
  --dist   build skell-<version>-<format> files into dist/

Pipeline: raw Tabfile (default download/skell_examples.tab) -> data_format.py produces
the universal HTML Tabfile (<b>, <br>, one blank line above the citation) ->
html_to_ansi.py produces the ANSI Tabfile for sdcv/dictd -> pyglossary converts:
stardict/sdcv/dictd use StarDict/DictOrg writers, yomichan/aard2 use HTML Tabfile.

Version defaults to w<headwords>; `--version` overrides it. Semicolon-separated
`--format` selects formats (default: all).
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
FORMATS = ("stardict", "sdcv", "dictd", "yomichan", "aard2")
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


def pyglossary_exe() -> str:
    exe = (
        Path(sys.executable)
        .with_name("pyglossary")
        .with_suffix(".exe" if sys.platform == "win32" else "")
    )
    return str(exe) if exe.is_file() else (shutil.which("pyglossary") or "")


def convert(
    source: Path,
    target: Path,
    write_format: str,
    name: str,
    write_options: tuple[str, ...] = (),
) -> bool:
    exe = pyglossary_exe()
    if not exe:
        log("WARNING: pyglossary not found (run `just setup` or install pyglossary)")
        return False
    command = [
        exe,
        "-u",
        "cmd",
        "--no-progress-bar",
        str(source),
        str(target),
        "--read-format=Tabfile",
        f"--write-format={write_format}",
        f"--name={name}",
        *[f"--write-options={value}" for value in write_options],
    ]
    result = subprocess.run(
        command,
        cwd=str(ROOT),
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode:
        detail = (result.stderr.strip() or result.stdout.strip()).splitlines()
        log(
            f"WARNING: {write_format} failed: {detail[-1] if detail else result.returncode}"
        )
    return result.returncode == 0


def normalize_ifo(stem: Path, name: str, description: str) -> None:
    path = Path(str(stem) + ".ifo")
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"(?m)^bookname=.*$", f"bookname={name}", text)
    if re.search(r"(?m)^description=", text):
        text = re.sub(r"(?m)^description=.*$", f"description={description}", text)
    else:
        text = text.rstrip("\n") + f"\ndescription={description}\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def zip_into(target: Path, stem: Path, exts: tuple[str, ...]) -> bool:
    files = [Path(str(stem) + ext) for ext in exts if Path(str(stem) + ext).is_file()]
    if not files:
        return False
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        for path in files:
            archive.write(path, arcname=path.name)
    log(f"{target.name}: {len(files)} files, {target.stat().st_size:,} B")
    return True


def safe_version(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-.")
    return cleaned or "w0"


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--data", action="store_true", help="write data/_skell-<version>.txt"
    )
    mode.add_argument("--dist", action="store_true", help="build dictionaries in --out")
    parser.add_argument(
        "--from",
        dest="source",
        default="download/skell_examples.tab",
        help="source Tabfile (default: download/skell_examples.tab)",
    )
    parser.add_argument(
        "--format",
        default="",
        help='semicolon-separated formats for --dist, e.g. "stardict;sdcv"',
    )
    parser.add_argument("--out", default="dist", help="output dir for --dist")
    parser.add_argument("--name", default="SkELL", help="dictionary bookname")
    parser.add_argument("--version", default="", help="version tag, e.g. w20665")
    args = parser.parse_args()

    source = Path(args.source)
    if not source.is_absolute():
        source = ROOT / source
    if not (source.is_file() and source.stat().st_size):
        raise SystemExit(f"missing Tabfile: {source} (run `just sync` first)")

    version = safe_version(
        args.version or f"w{sum(1 for _ in source.open(encoding='utf-8'))}"
    )

    if args.data:
        target = DATA / f"_skell-{version}.txt"
        py("data_format.py", str(source), str(target))
        return

    fmt = (
        [f.strip().lower() for f in args.format.split(";") if f.strip()]
        if args.format
        else list(FORMATS)
    )
    unknown = [f for f in fmt if f not in FORMATS]
    if unknown:
        raise SystemExit(
            f"unknown format(s): {', '.join(unknown)} (choose from {', '.join(FORMATS)})"
        )
    fmt = [f for f in fmt if f not in PLATFORM_SKIP]
    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    out.mkdir(parents=True, exist_ok=True)
    prefix = f"skell-{version}"
    description = (
        f"SKELL concordance examples | version {version} | Source: Sketch Engine SKELL "
        "| Citation: Baisa & Suchomel (2014) | personal offline use only"
    )
    produced: list[str] = []
    skipped: list[str] = []

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        html_tab = tmp / f"_skell-{version}.txt"
        ansi_tab = tmp / f"_skell-{version}-ansi.txt"
        py("data_format.py", str(source), str(html_tab))
        py("html_to_ansi.py", str(html_tab), str(ansi_tab))

        if "stardict" in fmt:
            stem = tmp / f"{prefix}-stardict"
            if convert(html_tab, stem, "Stardict", args.name):
                normalize_ifo(stem, args.name, description)
                if zip_into(out / f"{stem.name}.zip", stem, STAR_EXTS):
                    produced.append(f"{stem.name}.zip")
                else:
                    skipped.append("stardict")
            else:
                skipped.append("stardict")

        if "sdcv" in fmt:
            stem = tmp / f"{prefix}-sdcv"
            if convert(ansi_tab, stem, "Stardict", args.name):
                normalize_ifo(stem, args.name, description)
                if zip_into(out / f"{stem.name}.zip", stem, STAR_EXTS):
                    produced.append(f"{stem.name}.zip")
                else:
                    skipped.append("sdcv")
            else:
                skipped.append("sdcv")

        if "dictd" in fmt:
            stem = tmp / f"{prefix}-dictd"
            if convert(ansi_tab, stem, "DictOrg", args.name, ("dictzip=true",)):
                if zip_into(out / f"{stem.name}.zip", stem, DICTD_EXTS):
                    produced.append(f"{stem.name}.zip")
                else:
                    skipped.append("dictd")
            else:
                skipped.append("dictd")

        if "yomichan" in fmt:
            target = out / f"{prefix}-yomichan.zip"
            if convert(html_tab, target, "Yomichan", args.name):
                produced.append(target.name)
            else:
                skipped.append("yomichan")
                target.unlink(missing_ok=True)

        if "aard2" in fmt:
            target = out / f"{prefix}-aard2.slob"
            if convert(html_tab, target, "Aard2Slob", args.name):
                produced.append(target.name)
            else:
                skipped.append("aard2")
                target.unlink(missing_ok=True)

    log(f"-> {out}")
    for name in produced:
        log(f"  {name}")
    for name in skipped:
        reason = PLATFORM_SKIP.get(name) or "pyglossary missing or conversion failed"
        log(f"  SKIPPED ({name}): {reason}")


if __name__ == "__main__":
    main()
