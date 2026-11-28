# Infinite Jest — Chronology

A personal reading aid for David Foster Wallace's *Infinite Jest*. The novel is told out of order; this project indexes the book's passages, dates each one using the novel's own calendar (Subsidized Time), and renders them in **story order** on a local web page — gated at your current bookmark so it never spoils what you haven't read yet.

Everything runs offline against the copy of the book in this repo.

## Pipeline

```
ij.epub
        │
        ▼  parse_epub.py
paragraphs.json  +  sections.json
        │
        ▼  calibrate.py anchors.json
page_map.json           (ebook pages → your print edition's pages)
        │
        ▼  (hand work, with scan.py as a lens)
passages.json           (body and endnote passages)
        │
        ▼  resolve_dates.py
passages.json (sorted)  +  chronology.json
        │
        ▼  build_site.py
site/data.json  →  site/index.html
```

Run the scripts from this directory, in the order above:

```sh
python3 parse_epub.py                 # → paragraphs.json, sections.json
python3 calibrate.py                  # self-test the snippet locator
python3 calibrate.py anchors.json     # → page_map.json
python3 resolve_dates.py              # sorts passages.json, → chronology.json
python3 build_site.py                 # → site/data.json
cd site && python3 -m http.server     # open http://localhost:8000
```

`site/index.html` loads `data.json` via `fetch`, so it needs to be served rather than opened as a file.

## Scripts

| File | Purpose |
|---|---|
| `parse_epub.py` | Unzips the EPUB and turns it into a paragraph stream. Recovers what the plain-text version lost: real paragraph boundaries, the ebook's 1,438 page anchors, section headers (bold / all-caps runs carrying a date signature / headers fused onto a prose paragraph), and endnote markers. Splits body from "Notes and Errata" and merges header runs into 76 sections. The conversion also broke ~2,400 paragraphs into line-wrap fragments; these are flagged `joins_next` (not merged — `passages.json` addresses paragraphs by index, so the stream stays index-stable) and two leaked running-head lines are flagged `artifact`. |
| `calibrate.py` | Maps the ebook's internal pagination onto physical print pages. Given `anchors.json` (a print page number + a snippet from the top of that page), it locates each snippet in the text and fits a linear map. Body and notes are fitted separately because print sets the notes in smaller type. With no arguments it self-tests the locator. |
| `scan.py` | `python3 scan.py <section> [...] [--chars N]` — prints each paragraph's index, print page, length and opening text for a section (`↩` marks a line that wraps into the next). Used to find scene breaks by reading. |
| `resolve_dates.py` | Collapses each passage's date string (`YDAU-11-14`, `YGLAD-11`, `BS-1963-winter`, `YDAU`, or none) into a sortable `(era, year, month, day)` key, assigns a bucket label and a lane (`timeline` / `undated`), sorts `passages.json`, and writes `chronology.json`. |
| `build_site.py` | Bundles passages + prose + page numbers into `site/data.json`. Stitches `joins_next` fragments back into whole paragraphs (never across a passage boundary) and drops `artifact` lines. The spoiler gate lives here: `BOOKMARK` is your current print page, and no paragraph past it is written to the bundle at all. Bump `BOOKMARK` as you read and rebuild. |
| `detect_breaks.py` | **Negative result — kept so it isn't retried.** Tried to predict scene breaks from turnover in proper nouns; 88% recall but ~13% precision, and useless for deciding which sections need splitting. Scene breaks have to be found by reading. |

## Data files

| File | Contents |
|---|---|
| `ij.txt` | Plain-text copy of the novel. Superseded by the EPUB (hard-wrapped, no paragraph/page structure). |
| `ij.epub` | 10th Anniversary ebook (Eggers foreword), Calibre conversion. The source of truth for the pipeline. |
| `paragraphs.json` | `{"body": [...], "notes": [...]}`; each paragraph has `file`, `page` (ebook page), `header`, `img`, `notes` (endnote numbers cited), `text`, and optionally `joins_next` / `artifact` / `inline_header`. Generated; ~4.5 MB. |
| `sections.json` | The 76 sections: `header`, `first_para`/`last_para`, ebook `page_start`/`page_end`, paragraph and char counts, notes cited. Generated. |
| `anchors.json` | Hand-entered calibration points: `{"page": <print page>, "snippet": "<text at top of that page>"}`. |
| `page_map.json` | Fitted linear maps for body (ebook page → print page, clamped to 3–981) and notes (char offset → print page, 983–1079), plus edition metadata. Generated. |
| `years.json` | The nine Subsidized Time years in order (Y.W. … Y.D.A.U., Y.GLAD), as stated in the novel. B.S. (pre-Subsidization) years sort before all of them by real year. |
| `passages.json` | **The hand-made index**. Each has `from`/`to` (inclusive paragraph indices), `section` for body passages or `endnote` for note passages, `label`, `date`, `prec` (how the date was established: `header`, `day`, `month`, `season`, `year`, `era`, `span`, `inferred`, `thread`, `none`), `mode` (`scene`, `expository`, `mixed`, `reference`), plus optional `time`, `continues_from`, `crosses_midnight`, `nested_in_scene`, `date_conflict`, `date_source`, `depicts`, `note`. `resolve_dates.py` adds `sort_key`, `bucket`, `lane`, `span`. |
| `chronology.json` | Story-order spine: buckets of passage ids grouped by date label, each tagged `timeline` or `undated`. Generated. |
| `site/index.html` | Single-file viewer. Passages grouped by year → day in story order, with a sticky table of contents, a book-order ⇄ story-order map (hover to identify, click to jump), a reading-position slider (remembered in `localStorage`; ←/→ keys step it), full-text search (`/` to focus), mode filter chips (alt-click to solo), and an aside for undated passages. Endnote markers show the note’s print page on hover. Indexed endnote scenes show a plain endnote tag and the citing body page. |
| `site/data.json` | The bundle the site renders, gated at `BOOKMARK`: `bookmark`, `years`, `passages`, `buckets`. Generated; contains the book's text. |

## Workflow for extending the index

1. `python3 scan.py <section-index>` to see a section's paragraphs with print pages.
2. Read, decide where the scenes break and when each one happens, and add entries to `passages.json` (`from`, `to`, `section`, `label`, `date`, `prec`, `mode`, and a fresh `id`).
3. `python3 resolve_dates.py` — it will raise on an unparseable date or unknown year code.
4. Update `BOOKMARK` in `build_site.py` if you've read further, then `python3 build_site.py`.

## Date string format

- `YDAU-11-14` — day; `YDAU-11` — month; `YDAU-autumn` — season; `YDAU` — bare year. Year codes are the `abbr` in `years.json` with the dots removed (`YW`, `YTMP`, `YTSDB`, `YPW`, `YWQMD`, `YY`, `YDPAH`, `YDAU`, `YGLAD`).
- `BS-1963-winter` / `BS-1963` — a real pre-Subsidization year; `BS-spring`, `BS-earlier` — pre-Subsidization but year unknown.
- `null` — a reference document or passage with no position in time.

Unknown components sort to the end of their bucket, so a day-precise passage precedes a vaguer one in the same year.

### Indexing a scene in an endnote

Add a passage with a fresh numeric `id`, an `endnote` number, and inclusive `from` and `to` indices into `paragraphs.json`’s **notes** array. Use the usual label, mode, and dating fields. Pick the range for the event being dated. Multiple entries can point into the same note. For example, passage 221 covers note 304 at indices 1368–1437. Its opening dates Struck’s work on his paper to November 11 Y.D.A.U. at 2030h.

For separated parts of one scene, `excerpts` lists inclusive `[first, last]` pairs within the note. Set `from` and `to` to the outer bounds. For lettered material, supply the numbered parent in `endnote` and the letter in `subnote`. The EPUB places these paragraphs after note 388. Register the range confirmed by the EPUB link in `SUBNOTE_BOUNDS` in `build_site.py`. Entry 324f uses indices 1906–1908 and unlocks at the citation to 324.

Run `python3 resolve_dates.py` and `python3 build_site.py`. The build finds the note’s numbered marker in the indexed body, derives its citing passage and reveal page, and includes the selected prose once that page is within the bookmark. The slider uses the same page to reveal the whole scene. The map places it at the citation horizontally and its story date vertically.
