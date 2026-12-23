# share_skell

WordNet is freely redistributable. [SKELL](https://www.sketchengine.eu/) offers lookup, not export: the Baisa & Suchomel (2014) citation ends every entry. Keep published examples private.

Authors: Hy4🧙, DeepSeek-V4.1-Flash🧙, scillidan🤡

## Usage

Run `just` for the commands and their variants. Run `just check` for the same lightweight entry-point gate used by the other dictionary repositories.

Repeat `just sync` until its status block shows `words new: 0`. The WordNet word list and `state.sqlite3` are created automatically; reruns resume. The WordNet version actually used is written to `data/wordnet-version.txt`. Only if the endpoint returns `403 policy_default_denied`, put the browser `Cookie` header into `cookie.txt`.

## Log

```
# Publishing pre-release
gh release create w20655 data/_skell-w20655.txt --prerelease --title w20655 --notes ""
# Later updates
gh release upload w20655 data/_skell-w20665.txt --clobber
gh release edit w20655 --title w20665
```