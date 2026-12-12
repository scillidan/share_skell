# share_skell

WordNet is freely redistributable. [SKELL](https://www.sketchengine.eu/) offers lookup, not export: the Baisa & Suchomel (2014) citation ends every entry. Keep published examples private.

Authors: Hy4🧙‍♂️, DeepSeek-V4.1-Flash🧙‍♂️, scillidan🤡

## Usage

Run `just setup` once to install `pyglossary` and its optional deps into `.venv`; `just sync` and `just gen` use that venv.

Run `just` for the commands and their variants. Paths with `/` work on Windows too; `just` eats backslashes.

Repeat `just sync` until its status block shows `words new: 0`. The WordNet word list and `state.sqlite3` are created automatically; reruns resume. The WordNet version actually used is written to `data/wordnet-version.txt`. Only if the endpoint returns `403 policy_default_denied`, put the browser `Cookie` header into `cookie.txt`.

## Log

```
# Publishing pre-release
gh release create data-latest data/_skell-w20844.txt --prerelease \
  --title data-latest --notes ""
# Later updates
gh release upload data-latest data/_skell-w20844.txt --clobber
```