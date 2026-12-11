#!/usr/bin/env python3
"""Build words.txt from WordNet index.{noun,verb,adj,adv} files.

`core` = SemCor-attested lemmas + function-word patch; `full` = every lemma
(local experiments only). Ordering: tag count, sense count, alpha. WordNet
'_' in multiword lemmas becomes a space. No lexical data is committed.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_DATA = "lemmas.tsv"
DEFAULT_OUT = "words.txt"
POS_ORDER = {"n": 0, "v": 1, "a": 2, "r": 3}
INDEX_FILES = ("index.noun", "index.verb", "index.adj", "index.adv")


def find_index_file(directory: Path, name: str) -> Path | None:
    """WordNet archives differ: files may sit at the root or one level down."""
    direct = directory / name
    if direct.is_file():
        return direct
    matches = sorted(directory.rglob(name))
    return matches[0] if matches else None


def parse_index_file(path: Path, acc: dict) -> None:
    """Parse one WordNet index.* file.

    Format: lemma pos synset_cnt ptr_symbol... sense_cnt tagsense_cnt offsets...
    The first ~29 lines are the Princeton license header, not data.
    """
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        tokens = line.split()
        if len(tokens) < 6:
            continue
        lemma, pos = tokens[0], tokens[1]
        if pos not in POS_ORDER or not tokens[2].isdigit():
            continue
        try:
            ptr_count = int(tokens[3])
            i = 4 + ptr_count
            senses = int(tokens[i])
            tagged = int(tokens[i + 1])
            synsets = int(tokens[2])
        except (ValueError, IndexError):
            continue
        record = acc.setdefault(lemma, {"poses": set(), "senses": 0, "tagged": 0, "synsets": 0})
        record["poses"].add(pos)
        record["senses"] = max(record["senses"], senses)
        record["tagged"] += tagged
        record["synsets"] = max(record["synsets"], synsets)


def load_remote(directory: Path) -> list[dict]:
    if not directory.is_dir():
        raise SystemExit(f"WordNet directory not found: {directory}")
    acc: dict = {}
    found = []
    for name in INDEX_FILES:
        path = find_index_file(directory, name)
        if path is None:
            raise SystemExit(f"missing {name} under {directory}; is the archive extracted correctly?")
        parse_index_file(path, acc)
        found.append(path.name)
    rows = []
    for lemma, record in acc.items():
        poses = ",".join(sorted(record["poses"], key=lambda p: POS_ORDER[p]))
        rows.append({
            "lemma": lemma,
            "poses": poses.split(","),
            "synsets": record["synsets"],
            "senses": record["senses"],
            "tagged": record["tagged"],
            "multi": "_" in lemma,
            "alpha": bool(re.fullmatch(r"[a-z]+", lemma)),
        })
    print(f"remote WordNet: parsed {len(found)} index files, {len(rows):,} unique lemmas")
    return rows


def dump_tsv(rows: list[dict], path: Path) -> None:
    lines = ["# lemma\tposes\tsynsets\tsenses\ttagged"]
    for row in sorted(rows, key=lambda r: r["lemma"]):
        lines.append(
            f"{row['lemma']}\t{','.join(row['poses'])}\t{row['synsets']}"
            f"\t{row['senses']}\t{row['tagged']}"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    part.replace(path)
    print(f"dump-tsv: {len(rows):,} lemmas -> {path}")

# WordNet lacks function words and learner idioms; this patch fills the gap.
# Each element is one headword query (phrases are strings with spaces).
FUNCTION_WORDS: list[str] = [
    *("a an the this that these those some any each every either neither both all no "
      "another other such what which whose whatever whichever "
      "I you he she it we they me him her us them my your his its our their mine "
      "yours hers ours theirs myself yourself himself herself itself ourselves "
      "yourselves themselves one someone somebody anyone anybody nobody everybody "
      "something anything nothing everything who whom "
      "in on at by for with without from to of about above below under over "
      "through across among between behind before after during since until "
      "against along around beside besides beyond despite except inside outside "
      "near past regarding throughout toward towards upon within per via off up "
      "down out onto into "
      "and or but nor so yet because although though while whereas if unless "
      "whether as when whenever where wherever till once "
      "be am is are was were been being do does did have has had having will "
      "would shall should can could may might must need dare "
      "not very quite rather too also still already just only even almost nearly "
      "hardly scarcely rarely often usually always never sometimes ever soon "
      "later again twice here there now then thus hence therefore moreover "
      "furthermore however nevertheless otherwise instead besides indeed "
      "certainly probably possibly perhaps maybe").split(),
    "even if", "as if", "as though", "in case", "now that", "provided that",
    "ought to", "used to",
    "look forward to", "in order to", "as a result", "on the other hand",
    "in addition", "for example", "such as", "as well as", "rather than",
    "instead of", "due to", "owing to", "thanks to", "according to",
    "in terms of", "in case of", "by means of", "in spite of", "regardless of",
    "apart from", "along with", "together with", "as soon as", "as long as",
    "as far as", "no matter", "make sure", "take place", "take part in",
    "give up", "pick up", "figure out", "find out", "look up", "look after",
    "look into", "put off", "set up", "turn out", "turn down", "break down",
    "carry out", "come up with", "get along with", "get rid of", "keep up with",
    "run out of", "come across", "deal with", "depend on", "rely on",
    "belong to", "consist of", "result in", "lead to", "refer to",
    "account for", "be aware of", "be based on", "be likely to",
    "be supposed to", "be used to", "be able to", "have to", "had better",
    "would rather", "in charge of", "in front of", "in the end", "at least",
    "at most", "at first", "at last", "by the way", "in fact", "in general",
    "in particular", "of course", "on purpose", "on time", "in time",
    "by chance", "for sure", "for instance", "so far", "up to", "ahead of",
    "in common", "on behalf of", "with regard to", "as a matter of fact",
    "to be honest", "generally speaking", "strictly speaking", "even though",
    "if only", "what if", "how about", "a lot of", "a bit of", "a number of",
    "the rest of", "the majority of", "a great deal of", "plenty of",
    "more and more", "less and less", "sooner or later", "now and then",
]


def parse_patch() -> list[str]:
    out, seen = [], set()
    for text in FUNCTION_WORDS:
        text = text.strip().lower()
        if not text or text in seen:
            continue
        seen.add(text)
        out.append(text)
    return out


def load_rows(path: Path) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 5:
            continue
        lemma, poses, synsets, senses, tagged = parts
        rows.append({
            "lemma": lemma,
            "poses": poses.split(","),
            "synsets": int(synsets),
            "senses": int(senses),
            "tagged": int(tagged),
            "multi": "_" in lemma,
            "alpha": bool(re.fullmatch(r"[a-z]+", lemma)),
        })
    return rows


def clean_ok(text: str, allow_nonalpha: bool, max_words: int) -> bool:
    if not allow_nonalpha and not re.fullmatch(r"[a-z]+(?: [a-z]+)*", text):
        return False
    if len(text.split()) > max_words:
        return False
    return bool(text.strip())


def normalize(lemma: str) -> str:
    """WordNet joins multiword expressions with '_'; SKELL expects spaces."""
    return lemma.replace("_", " ")


def build(args: argparse.Namespace, base: Path, rows: list[dict]) -> tuple[list[str], dict]:
    # 'core' keeps only lemmas with a SemCor tag count (the sole corpus-
    # attestation signal WordNet ships); 'full' keeps everything.
    if args.preset == "core":
        rows = [r for r in rows if r["tagged"] > 0]

    if args.pos:
        wanted = set(args.pos.split(","))
        rows = [r for r in rows if wanted & set(r["poses"])]

    if args.exclude_multiword:
        rows = [r for r in rows if not r["multi"]]

    if args.order == "frequency":
        rows.sort(key=lambda r: (-r["tagged"], -r["senses"], -r["synsets"], r["lemma"]))
    else:
        rows.sort(key=lambda r: r["lemma"])

    words: list[str] = []
    seen: set[str] = set()

    def add(text: str) -> bool:
        text = text.strip().lower()
        if not text or text.startswith("#") or text in seen:
            return False
        if not clean_ok(text, args.allow_nonalpha, args.max_words):
            return False
        seen.add(text)
        words.append(text)
        return True

    # Functional words come first: WordNet barely covers them, and --limit
    # should never silently truncate the patch away.
    patch_count = 0
    if args.preset == "core" and not args.no_extras:
        for text in parse_patch():
            if add(text):
                patch_count += 1

    lemma_count = 0
    for r in rows:
        if add(normalize(r["lemma"])):
            lemma_count += 1

    extra_count = 0
    for raw in args.extra:
        path = Path(raw)
        if not path.is_absolute():
            path = base / path
        for line in path.read_text(encoding="utf-8").splitlines():
            if add(line):
                extra_count += 1

    if args.limit:
        words = words[: args.limit]

    stats = {
        "selected": len(rows),
        "patch": patch_count,
        "lemmas": lemma_count,
        "extra": extra_count,
        "final": len(words),
        "multiword": sum(1 for w in words if " " in w),
    }
    return words, stats


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_text(text, encoding="utf-8", newline="\n")
    part.replace(path)


def main() -> None:
    # Scripts live in scripts/; data files live in the repository root.
    base = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--wordnet-dir", default="", metavar="DIR",
                        help="extracted remote WordNet archive containing index.{noun,verb,adj,adv}")
    parser.add_argument("--data", default="", metavar="FILE",
                        help=f"pre-extracted lemma TSV (default: {DEFAULT_DATA} if present)")
    parser.add_argument("--dump-tsv", default="", metavar="FILE",
                        help="write the parsed lemma table as a cacheable TSV release asset")
    parser.add_argument("--out", default=str(base / DEFAULT_OUT),
                        help=f"output word list (default: {DEFAULT_OUT})")
    parser.add_argument("--preset", choices=("core", "full"), default="core",
                        help="core = attested lemmas + function-word patch; "
                             "full = every lemma (local experiments only)")
    parser.add_argument("--pos", default="",
                        help="comma-separated POS filter: n,v,a,r (default: all)")
    parser.add_argument("--order", choices=("frequency", "alpha"), default="frequency",
                        help="sort by SemCor tag count / senses, or alphabetically")
    parser.add_argument("--limit", type=int, default=None, help="keep only the first N entries")
    parser.add_argument("--max-words", type=int, default=5,
                        help="max words per multiword expression (default: 5)")
    parser.add_argument("--exclude-multiword", action="store_true",
                        help="drop every lemma containing '_'")
    parser.add_argument("--allow-nonalpha", action="store_true",
                        help="keep digits, apostrophes, dots, hyphens (default: drop)")
    parser.add_argument("--no-extras", action="store_true",
                        help="do not append the built-in functional-word patch")
    parser.add_argument("--extra", nargs="*", default=[], metavar="FILE",
                        help="append custom word lists (one per line)")
    args = parser.parse_args()

    args.out = Path(args.out)
    if not args.out.is_absolute():
        args.out = base / args.out

    def resolve(raw: str) -> Path:
        path = Path(raw)
        return path if path.is_absolute() else base / path

    if args.wordnet_dir:
        rows = load_remote(resolve(args.wordnet_dir))
    else:
        data = resolve(args.data) if args.data else base / DEFAULT_DATA
        if not data.is_file():
            raise SystemExit(
                f"lemma data not found: {data}\n"
                "This repo ships no lexical data. Use --wordnet-dir <extracted WordNet> "
                "or download lemmas.tsv from the latest release."
            )
        rows = load_rows(data)
        print(f"TSV: {len(rows):,} lemmas from {data.name}")

    if args.dump_tsv:
        dump_tsv(rows, resolve(args.dump_tsv))

    words, stats = build(args, base, rows)
    atomic_write(args.out, "\n".join(words) + "\n")
    print(f"preset={args.preset} pos={args.pos or 'all'} order={args.order}")
    print(f"selected lemmas: {stats['selected']:,} | kept: {stats['lemmas']:,}"
          f" | patch: {stats['patch']:,} | extra: {stats['extra']:,}")
    print(f"final: {stats['final']:,} headwords ({stats['multiword']:,} multiword) -> {args.out}")


if __name__ == "__main__":
    main()
