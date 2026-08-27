#!/usr/bin/env python3
"""Map physical-copy page numbers onto the EPUB's internal page anchors.

The EPUB (10th Anniversary ebook) paginates 1..1438 in its own layout, which
matches no print edition. Given anchors -- a physical page number plus a short
snippet from the top of that page -- this fits a map between the two coordinate
systems and reports residuals so a bad anchor is obvious.

Print sets the endnotes in smaller type than the main text, so body and notes
get separate linear segments.

Usage:
    python3 calibrate.py                  # self-test the locator
    python3 calibrate.py anchors.json     # fit; writes page_map.json
"""
import json, sys

FOLD = {"’": "'", "‘": "'", "“": '"', "”": '"',
        "—": " ", "–": " ", "-": " "}


def load():
    """Concatenated text with a page number and segment tag per character."""
    doc = json.load(open("paragraphs.json"))
    chunks, pages, segs = [], [], []
    for seg in ("body", "notes"):
        for p in doc[seg]:
            if p["header"] or not p["text"]:
                continue
            chunks.append(p["text"])
            pages.extend([p["page"]] * (len(p["text"]) + 1))
            segs.extend([seg] * (len(p["text"]) + 1))
    text = " ".join(chunks)
    return text, pages[:len(text)], segs[:len(text)]


def normalize(text, pages=None, segs=None):
    """Fold case, drop punctuation, collapse whitespace; carry pages/segs along.

    Typed-in snippets won't match the source's curly quotes and em dashes, so
    both sides go through this. Every kept character keeps its page, letting a
    match map straight back with no interpolation.
    """
    chars, cp, cs, prev_space = [], [], [], True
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
            cp.append(pages[i]); cs.append(segs[i])
    return "".join(chars), cp, cs


def find_unique(hay, ndl):
    at, hits = hay.find(ndl), []
    while at != -1 and len(hits) < 3:
        hits.append(at)
        at = hay.find(ndl, at + 1)
    return hits


def locate(snippet, hay, hay_pages, hay_segs):
    """(page, segment, matched_fragment) for `snippet`, or (None, reason, None).

    Falls back to progressively shorter fragments: the conversion sometimes
    splits display text across paragraphs, so a snippet copied off the page can
    straddle a boundary that does not exist in the source.
    """
    words = normalize(snippet)[0].split()
    if not words:
        return None, "empty", None
    for length in range(len(words), 2, -1):
        for start in range(0, len(words) - length + 1):
            frag = " ".join(words[start:start + length])
            hits = find_unique(hay, frag)
            if len(hits) == 1:
                return hay_pages[hits[0]], hay_segs[hits[0]], frag
    return None, "not found or ambiguous", None


def fit(points):
    """Least-squares physical = a*ebook + b."""
    n = len(points)
    xs = [p[0] for p in points]; ys = [p[1] for p in points]
    mx, my = sum(xs) / n, sum(ys) / n
    var = sum((x - mx) ** 2 for x in xs)
    if not var:
        return None, None
    a = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / var
    return a, my - a * mx


if __name__ == "__main__":
    text, pages, segs = load()
    hay, hp, hs = normalize(text, pages, segs)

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
            pg, _, _ = locate(" ".join(p["text"].split()[:12]), hay, hp, hs)
            if pg == p["page"]:
                ok += 1
            elif pg is None:
                amb += 1
            else:
                bad += 1
                print(f"  para {i}: expected page {p['page']} got {pg}")
        print(f"locator self-test: {ok} exact, {bad} wrong, {amb} not-unique")
        sys.exit(0 if not bad else 1)

    anchors = json.load(open(sys.argv[1]))
    for a in anchors:
        a["ebook"], a["segment"], a["matched"] = locate(a["snippet"], hay, hp, hs)
        if a["ebook"] is None:
            print(f"  !! p.{a['page']}: {a['segment']} -- {a['snippet'][:50]!r}")
        elif a["matched"] != normalize(a["snippet"])[0]:
            print(f"  ~  p.{a['page']}: matched on fragment {a['matched']!r}")

    # The notes boundary is known on both sides, so it anchors the notes segment.
    notes_start_ebook = min(p["page"] for p in
                            json.load(open("paragraphs.json"))["notes"] if p["page"])
    out = {}
    for seg in ("body", "notes"):
        pts = [(a["ebook"], a["page"]) for a in anchors
               if a["ebook"] is not None and a["segment"] == seg]
        if seg == "notes":
            pts.append((notes_start_ebook, 983))
        if len(pts) < 2:
            print(f"\n{seg}: need >=2 anchors, have {len(pts)}")
            continue
        a, b = fit(pts)
        out[seg] = {"slope": a, "intercept": b, "n": len(pts)}
        print(f"\n{seg}:  physical = {a:.5f} * ebook + {b:.2f}   ({len(pts)} anchors)")
        for x, y in sorted(pts):
            print(f"   ebook {x:>5}  ->  predicted p.{a*x+b:>7.1f}   "
                  f"actual p.{y:<5}  off {y-(a*x+b):+.1f}")
    json.dump({"segments": out, "notes_start_ebook": notes_start_ebook,
               "anchors": anchors}, open("page_map.json", "w"), indent=1)
    print("\nwrote page_map.json")
