#!/usr/bin/env python3
"""SKELL watcher core: polite, resumable example-sentence fetching.

Called by scripts/sync.py. Standard library only. The endpoint paths and JSON
field parsing are inherited from abdnh/skell-downloader (CC0-1.0).
"""

from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import html
import http.client
import json
import os
import random
import re
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# ------------------------------------------------------------------ config ----

DEFAULT_ENDPOINT = "https://skell.sketchengine.eu/api"
HOME_URL = "https://skell.sketchengine.eu/"
LANGS = ("English", "German", "Italian", "Czech", "Estonian", "Russian")

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
DELAY = 2.0
JITTER = 0.5
MAX_RETRIES = 5
BACKOFF = (1, 2, 4, 8, 30)
TIMEOUT = 30

# Scripts live in scripts/; state and word list stay one level up.
SCRIPT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_WORDS_FILE = "words.txt"
DEFAULT_COOKIE_FILE = "cookie.txt"
OUTPUT_DIR = "download"

CITATION = (
    "Examples: SkELL (Baisa & Suchomel, 2014), "
    "https://skell.sketchengine.eu/ - personal offline use only"
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS words(
  word TEXT NOT NULL,
  lang TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'new',  -- new | done | empty | failed
  tries INTEGER NOT NULL DEFAULT 0,
  error TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL DEFAULT '',
  PRIMARY KEY(word, lang)
);
CREATE INDEX IF NOT EXISTS idx_words_status ON words(status, word);
CREATE TABLE IF NOT EXISTS sentences(
  word TEXT NOT NULL,
  lang TEXT NOT NULL,
  idx INTEGER NOT NULL,
  left TEXT NOT NULL DEFAULT '',
  kwic TEXT NOT NULL DEFAULT '',
  right TEXT NOT NULL DEFAULT '',
  text TEXT NOT NULL,
  PRIMARY KEY(word, lang, idx)
);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""


class PolicyDenied(RuntimeError):
    """The edge policy rejected the request (403 policy_default_denied)."""


def log(message: str) -> None:
    print(f"[{dt.datetime.now():%H:%M:%S}] {message}", flush=True)


_LAST_REQUEST = 0.0


def polite_sleep() -> None:
    """Minimum gap between ANY two upstream requests, with jitter."""
    global _LAST_REQUEST
    now = time.monotonic()
    wait = max(0.0, DELAY - (now - _LAST_REQUEST)) + random.uniform(0, JITTER)
    if wait > 0:
        time.sleep(wait)
    _LAST_REQUEST = time.monotonic()


def retry_after(error: urllib.error.HTTPError, default: int) -> int:
    raw = error.headers.get("Retry-After", "")
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            try:
                when = email.utils.parsedate_to_datetime(raw)
                if when.tzinfo is None:
                    when = when.replace(tzinfo=dt.timezone.utc)
                return max(
                    0, int((when - dt.datetime.now(dt.timezone.utc)).total_seconds())
                )
            except (TypeError, ValueError):
                pass
    return max(30, default) if error.code == 429 else default


# ------------------------------------------------------------------ session ----


def load_cookie(args: argparse.Namespace, base: Path) -> str:
    """Cookie priority: --cookie > SKELL_COOKIE > BASE/cookie.txt."""
    if getattr(args, "cookie", ""):
        return args.cookie.strip()
    from_env = os.environ.get("SKELL_COOKIE", "").strip()
    if from_env:
        return from_env
    path = Path(getattr(args, "cookie_file", "") or DEFAULT_COOKIE_FILE)
    if not path.is_absolute():
        candidates = [SCRIPT_DIR / path, base / path]
        path = next((p for p in candidates if p.is_file()), base / path)
    if path.is_file():
        text = path.read_text(encoding="utf-8").strip()
        # Accept either a raw header value or a pasted "Cookie: ..." line.
        return re.sub(r"^\s*cookie\s*:\s*", "", text, flags=re.IGNORECASE).strip()
    return ""


class Session:
    def __init__(self, args: argparse.Namespace, base: Path):
        self.endpoint = (getattr(args, "endpoint", "") or DEFAULT_ENDPOINT).rstrip("/")
        self.lang = getattr(args, "lang", "English") or "English"
        self.cookie = load_cookie(args, base)
        jar = CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(jar)
        )
        self.requests = 0
        self.headers = {
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "en-US,en;q=0.9",
            "Referer": HOME_URL,
            "Origin": "https://skell.sketchengine.eu",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Site": "same-origin",
        }
        if self.cookie:
            self.headers["Cookie"] = self.cookie

    def bootstrap(self) -> None:
        """Best-effort visit to the front page to pick up Set-Cookie values."""
        if not self.endpoint.startswith("https://skell.sketchengine.eu"):
            return
        try:
            polite_sleep()
            self.requests += 1
            request = urllib.request.Request(HOME_URL, headers=self.headers)
            with self.opener.open(request, timeout=TIMEOUT) as response:
                response.read(1024)
            log("session bootstrap: front page reachable")
        except Exception as error:  # noqa: BLE001 - bootstrap is best-effort only
            log(f"session bootstrap skipped ({type(error).__name__})")

    def _once(self, url: str) -> bytes:
        polite_sleep()
        self.requests += 1
        request = urllib.request.Request(url, headers=self.headers)
        with self.opener.open(request, timeout=TIMEOUT) as response:
            return response.read()

    def fetch_bytes(self, path: str) -> bytes:
        url = f"{self.endpoint}/{path.lstrip('/')}"
        for attempt in range(MAX_RETRIES):
            try:
                return self._once(url)
            except urllib.error.HTTPError as error:
                if error.code == 403:
                    body = error.read().decode("utf-8", "replace")
                    hint = (
                        "The edge policy rejected this request (403 policy_default_denied). "
                        "The JSON endpoint is undocumented and may require a real browser "
                        "session. Put the Cookie header from a working browser tab into "
                        f"{DEFAULT_COOKIE_FILE} (or SKELL_COOKIE), then run `just sync` again. "
                        "If it still fails from this network, the site cannot be fetched here; "
                        "use the official Sketch Engine API instead."
                    )
                    raise PolicyDenied(
                        f"HTTP 403: {hint}\nresponse: {body[:200]}"
                    ) from error
                if (
                    error.code not in (429, 500, 502, 503, 504)
                    or attempt == MAX_RETRIES - 1
                ):
                    raise RuntimeError(f"HTTP {error.code}: {url}") from error
                wait = retry_after(error, BACKOFF[min(attempt, len(BACKOFF) - 1)])
                log(f"HTTP {error.code}; retrying in {wait}s")
                time.sleep(wait)
            except (
                urllib.error.URLError,
                TimeoutError,
                ConnectionError,
                http.client.HTTPException,
            ) as error:
                if attempt == MAX_RETRIES - 1:
                    raise RuntimeError(f"{type(error).__name__}: {url}") from error
                wait = BACKOFF[min(attempt, len(BACKOFF) - 1)]
                log(f"{type(error).__name__}; retrying in {wait}s")
                time.sleep(wait)
        raise RuntimeError(f"unreachable: {url}")

    def fetch_json(self, path: str) -> dict[str, Any]:
        value = json.loads(self.fetch_bytes(path).decode("utf-8"))
        if not isinstance(value, dict):
            raise RuntimeError(f"expected a JSON object from {path}")
        return value


def examples_path(word: str, lang: str) -> str:
    return f"concordance?query={urllib.parse.quote(word)}&lang={urllib.parse.quote(lang)}&format=json"


# ------------------------------------------------------------------ parsing ----


def join_parts(value: Any) -> str:
    """SKELL returns Left/Kwic/Right as lists of {'Str': ...} dicts."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        pieces = []
        for part in value:
            if isinstance(part, dict):
                pieces.append(str(part.get("Str", "")))
            elif isinstance(part, str):
                pieces.append(part)
        return "".join(pieces)
    return ""


def parse_lines(data: dict[str, Any]) -> list[tuple[str, str, str, str]]:
    """Drop blank and duplicate concordance lines (whitespace-normalized key)."""
    result: list[tuple[str, str, str, str]] = []
    seen: set[tuple[str, str]] = set()
    lines = data.get("Lines") or []
    if isinstance(lines, dict):
        lines = [lines]
    for line in lines:
        if not isinstance(line, dict):
            continue
        left = join_parts(line.get("Left"))
        kwic = join_parts(line.get("Kwic"))
        right = join_parts(line.get("Right"))
        full = left + kwic + right
        key = (re.sub(r"\s+", " ", full).strip().casefold(), kwic.strip())
        if not key[0] or key in seen:
            continue
        seen.add(key)
        result.append((left, kwic, right, full))
    return result


# --------------------------------------------------------------------- state ----


class DB:
    def __init__(self, base: Path):
        base.mkdir(parents=True, exist_ok=True)
        db_path = base / "state.sqlite3"
        # Some mounts reject journal files; fall back to a degraded commit,
        # which reduces crash safety (keep backups of state.sqlite3).
        for attempt in range(3):
            degraded = attempt > 0
            try:
                conn = sqlite3.connect(db_path)
            except sqlite3.OperationalError as error:
                if "disk I/O error" not in str(error) or attempt == 2:
                    raise
                time.sleep(0.3 * (attempt + 1))
                continue
            try:
                if degraded:
                    conn.execute("PRAGMA journal_mode=OFF")
                    conn.execute("PRAGMA synchronous=OFF")
                conn.executescript(SCHEMA)
                # A real write + commit: CREATE TABLE IF NOT EXISTS can be a
                # no-op that never touches the disk, so it cannot detect a
                # mount that rejects fsync(). Without this, the first INSERT
                # would fail mid-run on a connection already handed to callers.
                conn.execute(
                    "INSERT OR REPLACE INTO kv(k,v) VALUES('__io_probe__','1')"
                )
                conn.commit()
            except sqlite3.OperationalError as error:
                conn.close()
                if "disk I/O error" not in str(error) or attempt == 2:
                    raise
                if attempt == 0:
                    log(
                        "warning: SQLite write probe failed; retrying without journal/fsync "
                        "(filesystem limitation) - keep backups of state.sqlite3"
                    )
                time.sleep(0.3 * (attempt + 1))
                continue
            self.conn = conn
            return

    def __enter__(self) -> "DB":
        return self

    def __exit__(self, *args: object) -> None:
        self.conn.commit()
        self.conn.close()

    def commit(self) -> None:
        try:
            self.conn.commit()
        except sqlite3.OperationalError as error:
            if "disk I/O error" not in str(error):
                raise
            # Never change journal_mode inside a live transaction: it can
            # implicitly commit/rollback and silently drop the pending writes.
            # Roll back and fail loudly instead -- every headword is committed
            # individually, so a rerun resumes cleanly.
            self.conn.rollback()
            raise RuntimeError(
                "SQLite write failed (filesystem I/O error); this word was not "
                "saved, rerun to retry it"
            ) from error

    def get_kv(self, key: str) -> str:
        row = self.conn.execute("SELECT v FROM kv WHERE k=?", (key,)).fetchone()
        return row[0] if row else ""

    def set_kv(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v",
            (key, value),
        )

    def mark(self, word: str, lang: str, status: str, error: str = "") -> None:
        now = dt.datetime.now().isoformat(timespec="seconds")
        if status == "failed":
            self.conn.execute(
                "UPDATE words SET status=?, tries=tries+1, error=?, updated_at=? "
                "WHERE word=? AND lang=?",
                (status, error[:300], now, word, lang),
            )
        else:
            self.conn.execute(
                "UPDATE words SET status=?, error=?, updated_at=? WHERE word=? AND lang=?",
                (status, error[:300], now, word, lang),
            )

    def save_sentences(
        self, word: str, lang: str, rows: list[tuple[str, str, str, str]]
    ) -> None:
        self.conn.execute("DELETE FROM sentences WHERE word=? AND lang=?", (word, lang))
        self.conn.executemany(
            "INSERT INTO sentences(word,lang,idx,left,kwic,right,text) VALUES(?,?,?,?,?,?,?)",
            [(word, lang, i, *row) for i, row in enumerate(rows)],
        )

    def merge_sentences(
        self, word: str, lang: str, rows: list[tuple[str, str, str, str]]
    ) -> bool:
        """Import a remote baseline without ever shrinking local progress.

        Returns False when the headword already has sentences locally, in which
        case the local copy wins and no request is wasted re-fetching it."""
        if self.conn.execute(
            "SELECT 1 FROM sentences WHERE word=? AND lang=? LIMIT 1", (word, lang)
        ).fetchone():
            return False
        self.save_sentences(word, lang, rows)
        return True


def read_words(path: Path) -> list[str]:
    """Normalize whitespace/BOM and dedup so no word is requested twice."""
    words: list[str] = []
    seen: set[str] = set()
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        word = re.sub(r"\s+", " ", line).strip()
        if not word or word.startswith("#"):
            continue
        key = word.casefold()
        if key in seen:
            continue
        seen.add(key)
        words.append(word)
    return words


def import_words(db: DB, path: Path, lang: str) -> int:
    words = read_words(path)
    db.conn.executemany(
        "INSERT OR IGNORE INTO words(word,lang) VALUES(?,?)",
        [(word, lang) for word in words],
    )
    db.commit()
    return len(words)


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8")
    part.replace(path)


# ------------------------------------------------------------------ commands ----


def cmd_probe(db: DB, args: argparse.Namespace, session: Session, base: Path) -> None:
    word = args.word
    log(f"probe: {word!r} lang={session.lang} endpoint={session.endpoint}")
    log(f"cookie: {'loaded' if session.cookie else 'none'}")
    session.bootstrap()
    rows = parse_lines(session.fetch_json(examples_path(word, session.lang)))
    log(f"probe OK: {len(rows)} example(s) returned")
    for left, kwic, right, _ in rows[:3]:
        print(f"  {left}[{kwic}]{right}")
    db.set_kv("last_probe_at", dt.datetime.now().isoformat(timespec="seconds"))
    db.set_kv("endpoint", session.endpoint)


def cmd_fetch(db: DB, args: argparse.Namespace, session: Session, base: Path) -> None:
    words_file = Path(args.words)
    if not words_file.is_absolute():
        candidates = [SCRIPT_DIR / words_file, base / words_file]
        words_file = next((p for p in candidates if p.is_file()), base / words_file)
    if not words_file.is_file():
        raise SystemExit(
            f"word list not found: {words_file} (copy words.txt.example to words.txt)"
        )
    total = import_words(db, words_file, session.lang)
    log(f"word list: {total} entries from {words_file.name}")

    session.bootstrap()
    statuses = "('new','failed','empty')" if args.retry_empty else "('new','failed')"
    pending = db.conn.execute(
        f"SELECT word FROM words WHERE lang=? AND status IN {statuses} ORDER BY rowid",
        (session.lang,),
    ).fetchall()
    log(
        f"pending: {len(pending)} word(s)"
        + (" (including previously empty)" if args.retry_empty else "")
    )

    started = time.monotonic()
    done = empty = failed = 0
    for (word,) in pending:
        if args.limit and done + empty + failed >= args.limit:
            log(f"stop: --limit {args.limit} reached")
            break
        if (
            args.budget_minutes
            and (time.monotonic() - started) / 60 >= args.budget_minutes
        ):
            log(f"stop: --budget-minutes {args.budget_minutes} reached (resumable)")
            break
        try:
            data = session.fetch_json(examples_path(word, session.lang))
            rows = parse_lines(data)
            db.save_sentences(word, session.lang, rows)
            if rows:
                db.mark(word, session.lang, "done")
                done += 1
                log(f"{word}: {len(rows)} example(s)")
            else:
                db.mark(word, session.lang, "empty")
                empty += 1
                log(f"{word}: no examples (marked empty)")
        except PolicyDenied as error:
            raise SystemExit(str(error)) from error
        except Exception as error:
            db.mark(word, session.lang, "failed", f"{type(error).__name__}: {error}")
            failed += 1
            log(f"{word}: FAILED {type(error).__name__}: {error}")
        finally:
            db.commit()
    log(
        f"fetch done: {done} done, {empty} empty, {failed} failed "
        f"({session.requests} upstream request(s) this run; rerun to resume)"
    )


def cmd_status(db: DB, args: argparse.Namespace, session: Session, base: Path) -> None:
    for label, sql in [
        ("words", "SELECT COUNT(*) FROM words"),
        ("words done", "SELECT COUNT(*) FROM words WHERE status='done'"),
        ("words empty", "SELECT COUNT(*) FROM words WHERE status='empty'"),
        ("words new", "SELECT COUNT(*) FROM words WHERE status='new'"),
        ("words failed", "SELECT COUNT(*) FROM words WHERE status='failed'"),
        ("sentences", "SELECT COUNT(*) FROM sentences"),
        ("unique sentences", "SELECT COUNT(DISTINCT text) FROM sentences"),
    ]:
        print(f"{label:>14}: {db.conn.execute(sql).fetchone()[0]}")
    print(f"{'last probe':>14}: {db.get_kv('last_probe_at') or 'never'}")
    print(f"{'endpoint':>14}: {session.endpoint}")
    print(f"{'language':>14}: {session.lang}")
    print(f"{'cookie':>14}: {'loaded' if session.cookie else 'none'}")
    print(f"{'base':>14}: {base.resolve()}")


def _clean(value: str) -> str:
    """Collapse whitespace; SKELL leaves a stray space before final punctuation."""
    return re.sub(r"\s+", " ", value).strip()


def _sentence_html(left: str, kwic: str, right: str) -> str:
    """One example with the KWIC term in <b>, single-spaced, no space before punct."""
    key = html.escape(kwic.strip())
    parts = [html.escape(_clean(left)), f"<b>{key}</b>", html.escape(_clean(right))]
    sentence = " ".join(part for part in parts if part)
    return re.sub(r"\s+([.,;:!?])", r"\1", sentence)


def entry_html(lang: str, items: list[tuple[str, str, str, str]]) -> str:
    """Render one headword's examples as minimal HTML: plain digits, <b>, <br>."""
    lines = [
        f"{i}. {_sentence_html(left, kwic, right)}"
        for i, (left, kwic, right, _text) in enumerate(items, 1)
    ]
    meta = f"{html.escape(lang)} · {len(items)} examples · {html.escape(CITATION)}"
    return "<br>".join(lines) + "<br><br>" + meta


def grouped_rows(db: DB) -> list[tuple[str, str, list[tuple[str, str, str, str]]]]:
    rows = db.conn.execute(
        "SELECT word,lang,left,kwic,right,text FROM sentences ORDER BY word,lang,idx"
    ).fetchall()
    grouped: dict[tuple[str, str], list[tuple[str, str, str, str]]] = {}
    for word, lang, left, kwic, right, text in rows:
        grouped.setdefault((word, lang), []).append((left, kwic, right, text))
    return [(word, lang, items) for (word, lang), items in sorted(grouped.items())]


def cmd_export(db: DB, args: argparse.Namespace, session: Session, base: Path) -> None:
    groups = grouped_rows(db)
    if not groups:
        log("nothing to export yet; run `just sync` first")
        return
    out_dir = base / OUTPUT_DIR
    count = sum(len(items) for _, _, items in groups)

    if args.format == "jsonl":
        lines = []
        for word, lang, items in groups:
            for idx, (left, kwic, right, text) in enumerate(items):
                lines.append(
                    json.dumps(
                        {
                            "word": word,
                            "lang": lang,
                            "idx": idx,
                            "left": left,
                            "kwic": kwic,
                            "right": right,
                            "text": text,
                        },
                        ensure_ascii=False,
                    )
                )
        target = out_dir / "skell_sentences.jsonl"
        atomic_write(target, "\n".join(lines) + "\n")
    else:
        lines = []
        for word, lang, items in groups:
            body = entry_html(lang, items).replace("\t", " ").replace("\n", " ")
            lines.append(word.replace("\t", " ") + "\t" + body)
        target = out_dir / "skell_examples.tab"
        atomic_write(target, "\n".join(lines) + "\n")
    log(f"export: {count} sentence(s) for {len(groups)} headword(s) -> {target}")


def cmd_import_jsonl(
    db: DB, args: argparse.Namespace, session: Session, base: Path
) -> None:
    """Merge the portable JSONL cache into an empty state.sqlite3."""
    source = Path(args.file)
    if not source.is_absolute():
        candidates = [SCRIPT_DIR / source, base / source]
        source = next((p for p in candidates if p.is_file()), base / source)
    if not source.is_file():
        log(f"import-jsonl: no baseline at {source}, starting from empty state")
        return

    by_word: dict[tuple[str, str], list[tuple[str, str, str, str]]] = {}
    bad = 0
    with source.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
                word = str(row["word"])
                lang = str(row.get("lang") or session.lang)
                left = str(row.get("left", ""))
                kwic = str(row.get("kwic", ""))
                right = str(row.get("right", ""))
                text = str(row.get("text", "")) or (left + kwic + right)
                by_word.setdefault((word, lang), []).append((left, kwic, right, text))
            except (ValueError, KeyError, TypeError):
                bad += 1

    added_headwords = added_sentences = 0
    for (word, lang), items in by_word.items():
        db.conn.execute(
            "INSERT OR IGNORE INTO words(word,lang) VALUES(?,?)", (word, lang)
        )
        if db.merge_sentences(word, lang, items):
            db.mark(word, lang, "done")
            added_headwords += 1
            added_sentences += len(items)
    db.commit()
    log(
        f"import-jsonl: merged {added_sentences:,} sentence(s) / "
        f"{added_headwords:,} new headword(s) from {source.name} "
        f"({len(by_word) - added_headwords:,} already present, local copy kept)"
        + (f" ({bad} malformed lines skipped)" if bad else "")
    )


# --------------------------------------------------------------------- main ----


def add_session_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--lang", choices=LANGS, default="English", help="SKELL corpus language"
    )
    parser.add_argument(
        "--endpoint", default=DEFAULT_ENDPOINT, help="override the JSON API base URL"
    )
    parser.add_argument(
        "--cookie",
        default="",
        help="raw Cookie header value from a working browser tab",
    )
    parser.add_argument(
        "--cookie-file",
        default=DEFAULT_COOKIE_FILE,
        help=f"file containing the Cookie header (default: BASE/{DEFAULT_COOKIE_FILE})",
    )


def add_politeness_flags(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--delay",
        type=float,
        default=DELAY,
        help=f"minimum seconds between requests (default: {DELAY})",
    )
    parser.add_argument(
        "--jitter",
        type=float,
        default=JITTER,
        help=f"extra random seconds (default: {JITTER})",
    )
    parser.add_argument(
        "--max-retries",
        type=int,
        default=MAX_RETRIES,
        help=f"retries on 429/5xx/network errors (default: {MAX_RETRIES})",
    )
    parser.add_argument(
        "--retry-empty",
        action="store_true",
        help="re-check headwords that previously returned no examples",
    )


def apply_politeness(args: argparse.Namespace) -> None:
    global DELAY, JITTER, MAX_RETRIES
    DELAY = max(0.0, getattr(args, "delay", DELAY))
    JITTER = max(0.0, getattr(args, "jitter", JITTER))
    MAX_RETRIES = max(1, getattr(args, "max_retries", MAX_RETRIES))
    if getattr(args, "cmd", "") in ("probe", "fetch"):
        log(
            f"politeness: delay={DELAY}s jitter={JITTER}s retries={MAX_RETRIES} "
            "single-threaded, no concurrency"
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--base",
        default=str(Path(__file__).resolve().parent.parent),
        help="working directory for state/words/output (default: repository root)",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    probe = sub.add_parser("probe", help="verify the endpoint/session with one word")
    add_session_flags(probe)
    add_politeness_flags(probe)
    probe.add_argument("--word", default="good")

    fetch = sub.add_parser("fetch", help="fetch pending words (resumable)")
    add_session_flags(fetch)
    add_politeness_flags(fetch)
    fetch.add_argument(
        "--words",
        default=DEFAULT_WORDS_FILE,
        help=f"word list, one per line (default: BASE/{DEFAULT_WORDS_FILE})",
    )
    fetch.add_argument(
        "--limit", type=int, default=None, help="stop after this many processed words"
    )
    fetch.add_argument(
        "--budget-minutes",
        type=float,
        default=None,
        help="stop cleanly after this many minutes (resumable)",
    )

    status = sub.add_parser("status", help="print database progress")
    add_session_flags(status)

    importer = sub.add_parser("import-jsonl", help="merge the portable JSONL cache")
    add_session_flags(importer)
    importer.add_argument("--file", default="skell_sentences.jsonl")

    export = sub.add_parser("export", help="write JSONL or Tabfile source text")
    add_session_flags(export)
    export.add_argument("--format", choices=("jsonl", "tabfile"), default="tabfile")

    args = parser.parse_args()
    apply_politeness(args)
    base = Path(args.base)
    session = Session(args, base)
    try:
        with DB(base) as db:
            {
                "probe": cmd_probe,
                "fetch": cmd_fetch,
                "import-jsonl": cmd_import_jsonl,
                "status": cmd_status,
                "export": cmd_export,
            }[args.cmd](db, args, session, base)
    except PolicyDenied as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    main()
