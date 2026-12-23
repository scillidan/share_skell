#!/usr/bin/env python3
"""Fast local/CI gate for the shared dictionary build entry points."""

from pathlib import Path
import importlib.util
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
for name in (".justfile", "requirements.txt"):
    if not (ROOT / name).is_file():
        raise SystemExit(f"missing required file: {name}")

entry = ROOT / "scripts" / "gen.py"
for name in ("data_format.py", "html_to_ansi.py"):
    if not (ROOT / "scripts" / name).is_file():
        raise SystemExit(f"missing required file: scripts/{name}")

sources = sorted((ROOT / "scripts").glob("*.py"))
for path in sources:
    compile(path.read_text(encoding="utf-8"), str(path), "exec")

commands = [[sys.executable, str(entry), "--help"]]
sync = ROOT / "scripts" / "sync.py"
if sync.is_file():
    commands.append([sys.executable, str(sync), "--help"])
for command in commands:
    subprocess.run(command, cwd=ROOT, stdout=subprocess.DEVNULL, check=True)


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


dfmt = load("data_format")
body = dfmt.format_body(
    "1. A <b>apple</b><br /><br>2. <b>Apple</b> pie.<br><br><br>English · Citation &amp; SKELL"
)
assert (
    body
    == "1. A <b>apple</b><br>2. <b>Apple</b> pie.<br><br>English · Citation &amp; SKELL"
)

h2a = load("html_to_ansi")
ansi = h2a.convert(body)
assert ansi == (
    "1. A \x1b[1mapple\x1b[22m\\n2. \x1b[1mApple\x1b[22m pie.\\n\\nEnglish · Citation & SKELL"
)
assert "<" not in ansi and ">" not in ansi

print(f"check: {len(sources)} Python entry points OK")
