#!/usr/bin/env python3
"""`just sync`: fetch SKELL source data and keep generated Tabfiles separate.

Creates words.txt from WordNet on first run, keeps state.sqlite3 resumable,
and writes download/skell_examples.tab (HTML) plus download/skell_sentences.jsonl
(portable cache). The actual WordNet version used is recorded in
download/wordnet-version.txt. No dictionaries and no network publishing.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
DOWNLOAD = ROOT / "download"
WORDS = DOWNLOAD / "words.txt"
LEMMAS = DOWNLOAD / "lemmas.tsv"
WORDNET_DIR = DOWNLOAD / "wordnet-src"
BASELINE = DOWNLOAD / "skell_sentences.jsonl"
VERSION_FILE = DOWNLOAD / "wordnet-version.txt"

PRIMARY_WORDNET = "https://wordnetcode.princeton.edu/wn3.1.dict.tar.gz"
FALLBACK_WORDNET = "https://raw.githubusercontent.com/nltk/nltk_data/gh-pages/packages/corpora/wordnet.zip"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"


def log(message: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {message}", flush=True)


def run(script: str, *args: str, strict: bool = True) -> int:
    log(f"$ {script} " + " ".join(args))
    result = subprocess.run(
        [sys.executable, str(HERE / script), *args], cwd=str(ROOT), check=False
    )
    if strict and result.returncode:
        raise SystemExit(f"{script} exited {result.returncode}")
    return result.returncode


def http_get(url: str, timeout: int = 60, attempts: int = 3) -> bytes:
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            last = error
            if attempt < attempts - 1:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{url}: {last}")


def detect_version(url: str, directory: Path | None) -> str:
    """Record the version actually used, not a hard-coded label."""
    if url:
        match = re.search(r"wn(\d+(?:\.\d+)?)\.dict", url)
        if match:
            return match.group(1)
        if "nltk_data" in url or url.rsplit("/", 1)[-1] == "wordnet.zip":
            return "3.0"
    if directory:
        match = re.search(r"wn(\d+(?:\.\d+)?)", directory.name)
        if match:
            return match.group(1)
    return "local"


def record_version(version: str) -> None:
    DOWNLOAD.mkdir(parents=True, exist_ok=True)
    VERSION_FILE.write_text(version + "\n", encoding="utf-8", newline="\n")
    log(f"WordNet version: {version} -> {VERSION_FILE.name}")


def fetch_wordnet(args: argparse.Namespace) -> Path | None:
    if args.wordnet_dir:
        candidate = Path(args.wordnet_dir)
        if not candidate.is_absolute():
            candidate = ROOT / candidate
        if not candidate.is_dir():
            raise SystemExit(f"--wordnet-dir not found: {candidate}")
        record_version(detect_version("", candidate))
        return candidate
    if LEMMAS.is_file():
        return None
    if args.offline:
        raise SystemExit("offline: no words.txt/lemmas.tsv and no --wordnet-dir")

    DOWNLOAD.mkdir(parents=True, exist_ok=True)
    urls = (
        [args.wordnet_url] if args.wordnet_url else [PRIMARY_WORDNET, FALLBACK_WORDNET]
    )
    for url in urls:
        version = detect_version(url, None)
        suffix = (
            ".dict.tar.gz" if url.rsplit("/", 1)[-1].endswith(".tar.gz") else ".zip"
        )
        archive = DOWNLOAD / f"wn{version}{suffix}"
        log(f"downloading WordNet {version}: {url}")
        try:
            blob = http_get(url, timeout=600)
        except RuntimeError as error:
            log(f"unavailable ({error})")
            continue
        archive.write_bytes(blob)
        log(f"upstream sha256: {hashlib.sha256(blob).hexdigest()}")
        if WORDNET_DIR.exists():
            shutil.rmtree(WORDNET_DIR)
        WORDNET_DIR.mkdir(parents=True, exist_ok=True)
        if suffix == ".dict.tar.gz":
            with tarfile.open(archive, "r:gz") as handle:
                for member in handle.getmembers():
                    if (
                        Path(member.name).is_absolute()
                        or ".." in Path(member.name).parts
                    ):
                        raise SystemExit(f"unsafe archive path: {member.name}")
                handle.extractall(WORDNET_DIR)
        else:
            with zipfile.ZipFile(archive) as handle:
                handle.extractall(WORDNET_DIR)
        if sorted(WORDNET_DIR.rglob("index.noun")):
            record_version(version)
            log(f"WordNet {version} ready ({len(blob) / 1e6:.1f} MB)")
            return WORDNET_DIR
    raise SystemExit("no WordNet source reachable; use --wordnet-dir")


def ensure_word_list(args: argparse.Namespace) -> None:
    if not WORDS.is_file():
        directory = fetch_wordnet(args)
        command = [
            "--preset",
            args.preset,
            "--out",
            str(WORDS),
            "--dump-tsv",
            str(LEMMAS),
        ]
        command += (
            ["--wordnet-dir", str(directory)] if directory else ["--data", str(LEMMAS)]
        )
        if args.limit:
            command += ["--limit", str(args.limit)]
        run("wordnet_words.py", *command)
    log(f"word list: {len(WORDS.read_text(encoding='utf-8').splitlines()):,} headwords")
    if not VERSION_FILE.is_file():
        record_version("unknown")
    if BASELINE.is_file() and not (ROOT / "state.sqlite3").is_file():
        run("skell_watcher.py", "import-jsonl", "--file", str(BASELINE))


def fetch_examples(args: argparse.Namespace) -> None:
    session = ["--endpoint", args.endpoint] if args.endpoint else []
    flags = ["--delay", str(args.delay), "--jitter", str(args.jitter)]
    if args.retry_empty:
        flags += ["--retry-empty"]

    if run(
        "skell_watcher.py", "probe", "--word", "good", *session, *flags, strict=False
    ):
        log("probe failed; existing state preserved, rerun `just sync`")
        return
    command = [
        "fetch",
        "--words",
        str(WORDS),
        "--budget-minutes",
        str(args.budget_minutes),
        *session,
        *flags,
    ]
    if args.limit:
        command += ["--limit", str(args.limit)]
    run("skell_watcher.py", *command, strict=False)
    run("skell_watcher.py", "status", *session, strict=False)


def export_sources() -> None:
    DOWNLOAD.mkdir(parents=True, exist_ok=True)
    run("skell_watcher.py", "export", "--format", "tabfile", strict=False)
    run("skell_watcher.py", "export", "--format", "jsonl", strict=False)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--preset", choices=("core", "full"), default="core")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--budget-minutes", type=float, default=45.0)
    parser.add_argument("--delay", type=float, default=2.0)
    parser.add_argument("--jitter", type=float, default=0.5)
    parser.add_argument("--retry-empty", action="store_true")
    parser.add_argument("--endpoint", default="")
    parser.add_argument("--wordnet-dir", default="")
    parser.add_argument("--wordnet-url", default="")
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()

    ensure_word_list(args)
    fetch_examples(args)
    export_sources()


if __name__ == "__main__":
    main()
