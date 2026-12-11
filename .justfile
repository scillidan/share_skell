_default:
    @just --list

[doc('''
just sync [--preset core|full (default: core)] [--limit 5000] [--budget-minutes 60] [--delay 3]
''')]
sync *args:
    uv run python scripts/sync.py {{args}}

[doc('''
just gen --data [--from data/skell_examples.tab] [--version 20261210]
just gen --dist [--format "stardict;sdcv"] [--from data/_skell-w20844.txt] [--version 20261210]
''')]
gen *args:
    uv run --with pyglossary python scripts/gen.py {{args}}
