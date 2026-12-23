_default:
    @just --list

[doc('install the venv dependencies (`just sync`/`gen` use .venv)')]
setup:
    uv venv --allow-existing .venv
    uv pip install --python .venv -r requirements.txt

[doc('''
just sync [--preset core|full (default: core)] [--limit 5000] [--budget-minutes 60] [--delay 3]
''')]
sync *args:
    uv run python scripts/sync.py {{ args }}

[doc('''
just gen --data [--from download/skell_examples.tab] [--version 20261210]
just gen --dist [--format "stardict;sdcv"] [--from data/_skell-w20844.txt] [--version 20261210]
''')]
gen *args:
    uv run python scripts/gen.py {{ args }}

[doc('check the shared local/Action build entry points')]
check:
    uv run python scripts/check.py
