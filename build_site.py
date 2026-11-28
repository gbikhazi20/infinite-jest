#!/usr/bin/env python3
"""Bundle the passage index plus prose into one local data file for the site.

Runs entirely offline against your own copy of the book. The output contains
the novel's text, so it stays on disk -- it is not something to publish.

The spoiler gate is applied HERE, at build time: nothing past BOOKMARK is
written into the bundle at all, so it cannot leak through the page source.
"""
import json, os, re

BOOKMARK = 981          # your print page; nothing beyond this is emitted
OUT = "site/data.json"


def glue(a, b):
    """Join two wrapped lines; no space after a hyphen or a numeric en-dash."""
    if a.endswith("-") or (a.endswith("\u2013") and b[:1].isdigit()):
        return a + b
    return a + " " + b


# Lettered notes occupy a separate block at the end of this edition. These
# inclusive bounds come from the EPUB links for the indexed lettered notes.
SUBNOTE_BOUNDS = {(324, "f"): (1906, 1908)}


def note_ranges(p, starts, notes_end):
    number = p["endnote"]
    letter = p.get("subnote")
    if letter:
        bounds = SUBNOTE_BOUNDS.get((number, letter))
    elif number in starts:
        bounds = starts[number], starts.get(number + 1, notes_end) - 1
    else:
        bounds = None
    first, last = p["from"], p["to"]
    if not bounds or not bounds[0] <= first <= last <= bounds[1]:
        raise ValueError(f"Passage {p['id']} falls outside endnote {number}{letter or ''}")
    ranges = p.get("excerpts", [[first, last]])
    previous = first - 1
    for a, b in ranges:
        if not previous < a <= b <= last:
            raise ValueError(f"Invalid excerpt in passage {p['id']}: {a}..{b}")
        previous = b
    if not ranges or ranges[0][0] != first or ranges[-1][1] != last:
        raise ValueError(f"Excerpt bounds disagree in passage {p['id']}")
    return ranges


def main():
    ps = json.load(open("passages.json"))
    doc = json.load(open("paragraphs.json"))
    body, notes = doc["body"], doc["notes"]
    pm = json.load(open("page_map.json"))
    b, nt = pm["body"], pm["notes"]

    def page(e):
        return round(min(max(b["slope"] * e + b["intercept"], 3), 981))

    # note number -> print page where the note starts, via the notes segment's
    # char-offset map (offsets computed as in calibrate.notes_offsets). Notes
    # are found in order: a paragraph opening "N." where N is the next number,
    # so a stray "39." inside a note's text is not mistaken for note 39.
    npage, starts, run, want = {}, {}, 0, 1
    lo, hi = nt["clamp"]
    for i, p in enumerate(notes):
        m = re.match(r"(\d+)\.", p["text"])
        if m and int(m.group(1)) == want:
            starts[want] = i
            npage[want] = round(min(max(nt["slope"] * run + nt["intercept"], lo), hi))
            want += 1
        run += len(p["text"])

    notes_end = next((i for i in range(starts[want - 1] + 1, len(notes))
                      if notes[i]["text"].startswith("a.")), len(notes))

    citations = {}
    for passage in ps:
        if "endnote" in passage:
            continue
        for q in body[passage["from"]:passage["to"] + 1]:
            for number in q["notes"]:
                citations[number] = (passage, page(q["page"]))

    out, kept, dropped, joined = [], 0, 0, 0
    for p in ps:
        stream = body
        number = p.get("endnote")
        parent = p
        ranges = [(p["from"], p["to"])]
        letter = p.get("subnote", "")
        if number is not None:
            ranges = note_ranges(p, starts, notes_end)
            parent, reveal = citations[number]
            if reveal > BOOKMARK:
                continue
            stream = notes
        paras = []
        for first, last in ranges:
            prev_i = None       # never stitch across a gap between excerpts
            for i in range(first, last + 1):
                q = stream[i]
                prose = q["text"]
                if number is not None:
                    if letter and i == SUBNOTE_BOUNDS[number, letter][0]:
                        prose = prose.removeprefix(f"{letter}.").lstrip()
                    elif i == starts[number]:
                        prose = prose.removeprefix(f"{number}.").lstrip()
                    prose = prose.removesuffix("(back to text)").rstrip()
                if q.get("artifact") or (number is None and q["header"]) or not prose:
                    continue
                pg = reveal if number is not None else page(q["page"])
                if pg > BOOKMARK:               # hard gate: never emitted
                    dropped += 1
                    continue
                refs = [] if number is not None else [{"n": n, "p": npage[n]} for n in q["notes"]]
                # Stitch a wrapped line onto the paragraph it belongs to. The join
                # never crosses the passage boundary, so a hand-placed cut holds.
                if paras and prev_i is not None and stream[prev_i].get("joins_next") \
                        and paras[-1]["i"] == prev_i:
                    prev = paras[-1]
                    prev["t"] = glue(prev["t"], prose)
                    prev["n"].extend(refs)
                    prev["i"] = i                    # so the next fragment can chain
                    prev_i = i
                    joined += 1
                    continue
                if first != p["from"] and prev_i is None:
                    prose = "[…] " + prose
                paras.append({"i": i, "p": pg, "t": prose, "n": refs})
                prev_i = i
                kept += 1
        if number is not None:
            for q in paras:
                q["t"] = q["t"].removesuffix("(back to text)").rstrip()
        if not paras:
            continue
        out.append({
            **({"endnote": number, "cited_by": parent["id"]} if number is not None else {}),
            **({"subnote": letter} if letter else {}),
            "id": p["id"], "sec": parent["section"], "label": p["label"],
            "date": p["date"], "prec": p["prec"], "mode": p["mode"],
            "bucket": p["bucket"], "lane": p["lane"], "span": p["span"],
            "key": p["sort_key"], "time": p.get("time"),
            "p0": paras[0]["p"], "p1": paras[-1]["p"],
            "cont": p.get("continues_from"), "conflict": p.get("date_conflict"),
            "src": p.get("date_source"), "depicts": p.get("depicts"),
            "note": p.get("note"), "paras": paras,
        })

    buckets = []
    for p in sorted(out, key=lambda p: (p["key"], p["p0"])):
        if not buckets or buckets[-1]["bucket"] != p["bucket"]:
            buckets.append({"bucket": p["bucket"], "lane": p["lane"],
                            "span": p["span"], "key": p["key"], "ids": []})
        buckets[-1]["ids"].append(p["id"])

    years = json.load(open("years.json"))["subsidised"]
    os.makedirs("site", exist_ok=True)
    json.dump({"bookmark": BOOKMARK, "years": years,
               "passages": out, "buckets": buckets},
              open(OUT, "w"))
    mb = os.path.getsize(OUT) / 1e6
    print(f"{OUT}: {len(out)} passages, {kept:,} paragraphs "
          f"({joined:,} wrapped lines stitched back), {mb:.1f} MB")
    print(f"withheld by the build-time gate: {dropped:,} paragraphs past p.{BOOKMARK}")
    print(f"buckets: {len(buckets)} "
          f"({sum(1 for x in buckets if x['lane']=='timeline')} timeline, "
          f"{sum(1 for x in buckets if x['lane']=='undated')} undated)")


if __name__ == "__main__":
    main()
