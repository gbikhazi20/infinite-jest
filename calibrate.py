#!/usr/bin/env python3
"""Map physical-copy page numbers onto the EPUB's internal page anchors.

The EPUB (10th Anniversary ebook) paginates 1..1438 in its own layout, which
matches no print edition. Given anchors -- a physical page number plus a short
snippet from the top of that page -- this fits a map between the two coordinate
systems and reports residuals so a bad anchor is obvious.

Print sets the endnotes in smaller type than the main text, so body and notes
get separate linear segments:
  body:  print page = slope * ebook page + intercept, clamped to the body pages
  notes: print page = slope * char offset into the notes + intercept
The notes use a character offset (see notes_offsets) rather than the ebook
page, because the ebook's notes pages are too coarse and uneven to fit on.
The print edition's first and last notes pages are known, so they anchor the
notes segment alongside any anchors you supply.

Usage:
    python3 calibrate.py                  # self-test the locator
    python3 calibrate.py anchors.json     # fit; writes page_map.json
"""
import json, sys

FOLD = {"’": "'", "‘": "'", "“": '"', "”": '"',
        "—": " ", "–": " ", "-": " "}

EDITION = {
    "epub": "10th Anniversary ebook (Eggers foreword)",
    "print": {"body_last": 981, "notes_first": 983, "notes_last": 1079},
}
BODY_FIRST = 3


def notes_offsets(notes):
    """Char offset at which each notes paragraph starts.

    The coordinate the notes segment is fitted in. build_site.py computes it
    the same way, so keep the two in step.
    """
    offs, run = [], 0
    for p in notes:
        offs.append(run)
        run += len(p["text"])
    return offs, run


def load():
    """Concatenated text with a page, segment and notes offset per character."""
    doc = json.load(open("paragraphs.json"))
    noff, _ = notes_offsets(doc["notes"])
    chunks, pages, segs, offs = [], [], [], []
    for seg in ("body", "notes"):
        for k, p in enumerate(doc[seg]):
            if p["header"] or not p["text"]:
                continue
            chunks.append(p["text"])
            n = len(p["text"]) + 1
            pages.extend([p["page"]] * n)
            segs.extend([seg] * n)
            if seg == "notes":
                offs.extend(noff[k] + j for j in range(n))
            else:
                offs.extend([None] * n)
    text = " ".join(chunks)
    return text, pages[:len(text)], segs[:len(text)], offs[:len(text)]


def normalize(text, pages=None, segs=None, offs=None):
    """Fold case, drop punctuation, collapse whitespace; carry pages/segs/offs.

    Typed-in snippets won't match the source's curly quotes and em dashes, so
    both sides go through this. Every kept character keeps its page, letting a
    match map straight back with no interpolation.
    """
    chars, cp, cs, co, prev_space = [], [], [], [], True
    for i, c in enumerate(text):
        c = FOLD.get(c, c).lower()
        if c.isspace():
            if prev_space:
                continue
            chars.append(" "); prev_space = True
        elif c.isalnum() or c == "'":
            chars.append(c); prev_space = False
        else:
            continue
        if pages is not None:
            cp.append(pages[i]); cs.append(segs[i]); co.append(offs[i])
    return "".join(chars), cp, cs, co


def find_unique(hay, ndl):
    at, hits = hay.find(ndl), []
    while at != -1 and len(hits) < 3:
        hits.append(at)
        at = hay.find(ndl, at + 1)
    return hits


def locate(snippet, hay, hay_pages, hay_segs, hay_offs):
    """(page, segment, matched_fragment, notes_offset), or (None, reason, None, None).

    Falls back to progressively shorter fragments: the conversion sometimes
    splits display text across paragraphs, so a snippet copied off the page can
    straddle a boundary that does not exist in the source.
    """
    words = normalize(snippet)[0].split()
    if not words:
        return None, "empty", None, None
    for length in range(len(words), 2, -1):
        for start in range(0, len(words) - length + 1):
            frag = " ".join(words[start:start + length])
            hits = find_unique(hay, frag)
            if len(hits) == 1:
                h = hits[0]
                return hay_pages[h], hay_segs[h], frag, hay_offs[h]
    return None, "not found or ambiguous", None, None


def fit(points):
    """Least-squares physical = a*x + b."""
    n = len(points)
    xs = [p[0] for p in points]; ys = [p[1] for p in points]
    mx, my = sum(xs) / n, sum(ys) / n
    var = sum((x - mx) ** 2 for x in xs)
    if not var:
        return None, None
    a = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var
    return a, my - a * mx


def report(name, pts, a, b, unit):
    print(f"\n{name}:  physical = {a:.8g} * {unit} + {b:.2f}   ({len(pts)} points)")
    for x, y, why in sorted(pts):
        print(f"   {unit} {x:>7}  ->  predicted p.{a*x+b:>7.1f}   "
              f"actual p.{y:<5}  off {y-(a*x+b):+.1f}   {why}")


if __name__ == "__main__":
    text, pages, segs, offs = load()
    hay, hp, hs, ho = normalize(text, pages, segs, offs)

    if len(sys.argv) < 2:
        body = json.load(open("paragraphs.json"))["body"]
        # Assert the right invariant: a snippet must resolve to the page of the
        # paragraph it was taken from. (Comparing against a section's start page
        # fails spuriously whenever a header spans several paragraphs or pages.)
        ok = bad = amb = 0
        for i in range(0, len(body), 37):
            p = body[i]
            if p["header"] or len(p["text"]) < 90:
                continue
            pg = locate(" ".join(p["text"].split()[:12]), hay, hp, hs, ho)[0]
            if pg == p["page"]:
                ok += 1
            elif pg is None:
                amb += 1
            else:
                bad += 1
                print(f"  para {i}: expected page {p['page']} got {pg}")
        print(f"locator self-test: {ok} exact, {bad} wrong, {amb} not-unique")
        sys.exit(0 if not bad else 1)

    doc = json.load(open("paragraphs.json"))
    body_pages = [p["page"] for p in doc["body"] if p["page"]]
    notes_pages = [p["page"] for p in doc["notes"] if p["page"]]
    _, notes_total = notes_offsets(doc["notes"])
    pr = EDITION["print"]

    anchors = json.load(open(sys.argv[1]))
    body_pts, notes_pts = [], []
    for a in anchors:
        ebook, seg, matched, off = locate(a["snippet"], hay, hp, hs, ho)
        if ebook is None:
            print(f"  !! p.{a['page']}: {seg} -- {a['snippet'][:50]!r}")
            continue
        if matched != normalize(a["snippet"])[0]:
            print(f"  ~  p.{a['page']}: matched on fragment {matched!r}")
        if seg == "body":
            body_pts.append((ebook, a["page"], "anchor"))
        else:
            notes_pts.append((off, a["page"], "anchor"))

    # The notes' first and last print pages are known, so they anchor the
    # notes segment: offset 0 opens p.notes_first, the end closes p.notes_last.
    notes_pts += [(0, pr["notes_first"], "first notes page"),
                  (notes_total, pr["notes_last"], "last notes page")]

    out = {}
    if len(body_pts) < 2:
        sys.exit(f"\nbody: need >=2 anchors, have {len(body_pts)}")
    a, b = fit([(x, y) for x, y, _ in body_pts])
    report("body", body_pts, a, b, "ebook page")
    last = a * max(body_pages) + b
    out["body"] = {
        "space": "ebook_page", "slope": a, "intercept": b,
        "anchors": len(body_pts),
        "status": f"predicts last body page {last:.1f} vs stated "
                  f"{pr['body_last']} (not an anchor)",
        "residuals_pages": [round(y - (a * x + b), 2) for x, y, _ in body_pts],
        "clamp": [BODY_FIRST, pr["body_last"]],
    }

    a, b = fit([(x, y) for x, y, _ in notes_pts])
    report("notes", notes_pts, a, b, "char offset")
    out["notes"] = {
        "space": "notes_char_offset", "slope": a, "intercept": b,
        "anchors": len(notes_pts), "chars_per_page": 1 / a,
        "status": "fitted on " + ", ".join(
            f"p.{y} ({why})" for _, y, why in sorted(notes_pts)),
        "residuals_pages": [round(y - (a * x + b), 2) for x, y, _ in sorted(notes_pts)],
        "clamp": [pr["notes_first"], pr["notes_last"]],
    }

    out["edition"] = {
        "epub": EDITION["epub"],
        "ebook_pages": {"body": [min(body_pages), max(body_pages)],
                        "notes": [min(notes_pages), max(notes_pages)]},
        "print": pr,
    }
    json.dump(out, open("page_map.json", "w"), indent=1)
    print("\nwrote page_map.json")
