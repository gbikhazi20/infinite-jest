# AGENTS.md

Offline pipeline that indexes and dates the passages of *Infinite Jest* and renders
them in story order in `site/index.html`. Pure Python 3 standard library — no package
manifest, no test framework, no CI. Run every script from the repo root; they use
relative paths. `README.md` documents the pipeline and data schemas in detail.

## Commands

Verify the page-mapping locator (self-test; exits non-zero on a wrong mapping):

```sh
python3 calibrate.py
```

Full rebuild, in this order:

```sh
python3 parse_epub.py              # ij.epub -> paragraphs.json, sections.json
python3 calibrate.py anchors.json  # -> page_map.json
python3 resolve_dates.py           # re-sorts passages.json -> chronology.json
python3 build_site.py              # -> site/data.json
cd site && python3 -m http.server  # index.html fetch()es data.json, so serve it
```

`parse_epub.py` shells out to the `unzip` CLI. `resolve_dates.py` raising on an
unparseable date or unknown year code *is* the validation step.

## Invariants that silently break the build

- **`paragraphs.json` is index-stable.** `passages.json` addresses paragraphs by
  `from`/`to` index, so never insert, delete, or merge paragraphs in the parse
  output. Line-wrap fragments are flagged `joins_next` and stitched later by
  `build_site.py`. Re-running `parse_epub.py` regenerates the indices and can
  invalidate every entry in `passages.json`.
- **`resolve_dates.py` rewrites `passages.json` in place** (re-sorts it, adds
  `sort_key`/`bucket`/`lane`/`span`). Run it after any hand edit to `passages.json`.
- **`BOOKMARK` in `build_site.py:12` is the spoiler gate** — nothing past that print
  page is written to `site/data.json` at all. Bump it as you read, then rebuild.
- Note pagination is computed in two places that must stay in step:
  `calibrate.notes_offsets` and the `npage` loop in `build_site.py`.

## Files

- `passages.json` is the only hand-authored index (169 passages); see README for its
  schema and the Subsidized-Time date-string format.
- `site/index.html` is hand-maintained; `site/data.json` is generated and contains
  the novel's full text.

## Don't

- `detect_breaks.py` is a documented negative result (88% recall, ~13% precision).
  Scene breaks are found by reading; don't retry it.
