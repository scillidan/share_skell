# share_skell

WordNet is freely redistributable. [SKELL](https://www.sketchengine.eu/) offers lookup, not export: the Baisa & Suchomel (2014) citation ends every entry. Keep published examples private.

Authors: Hy4🧙, DeepSeek-V4.1-Flash🧙, scillidan🤡

## Usage

Pipeline: `download/skell_examples.tab` source Tabfile -> `scripts/data_format.py` -> canonical HTML Tabfile `.txt` (`data/_skell-<version>.txt`, only `<b>` and `<br>`, with `<br><br>` above the trailing citation) -> `scripts/html_to_ansi.py` -> ANSI Tabfile. PyGlossary builds `stardict` and `yomichan`/`aard2` from the HTML Tabfile, and `sdcv`/`dictd` from the ANSI Tabfile. `data/` contains only generated Tabfiles; downloads, caches, and other source data stay in `download/`.

Run `just` for the commands and their variants. Run `just check` for the same lightweight entry-point gate used by the other dictionary repositories.

Repeat `just sync` until its status block shows `words new: 0`. The WordNet word list and `state.sqlite3` are created automatically; reruns resume. The WordNet version actually used is written to `download/wordnet-version.txt`. Only if the endpoint returns `403 policy_default_denied`, put the browser `Cookie` header into `cookie.txt`.

## Log

```
# Publishing pre-release (.txt from `just gen --data`, canonical HTML Tabfile in data/)
gh release create w20655 data/_skell-w20655.txt --prerelease --title w20655 --notes ""
# Later updates
gh release upload w20655 data/_skell-w20665.txt --clobber
gh release edit w20655 --title w20665
```