#!/usr/bin/env python3
"""Bundle the passage index plus prose into one local data file for the site.

Runs entirely offline against your own copy of the book. The output contains
the novel's text, so it stays on disk -- it is not something to publish.

The spoiler gate is applied HERE, at build time: nothing past BOOKMARK is
written into the bundle at all, so it cannot leak through the page source.
"""
import json, os, re

BOOKMARK = 920          # your print page; nothing beyond this is emitted
OUT = "site/data.json"


def glue(a, b):
    """Join two wrapped lines; no space after a hyphen or a numeric en-dash."""
    if a.endswith("-") or (a.endswith("\u2013") and b[:1].isdigit()):
        return a + b
    return a + " " + b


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
    npage, run, want = {}, 0, 1
    lo, hi = nt["clamp"]
    for p in notes:
        m = re.match(r"(\d+)\.", p["text"])
        if m and int(m.group(1)) == want:
            npage[want] = round(min(max(nt["slope"] * run + nt["intercept"], lo), hi))
            want += 1
        run += len(p["text"])

    out, kept, dropped, joined = [], 0, 0, 0
    for p in ps:
        paras, prev_i = [], None       # prev_i: last real paragraph seen
        for i in range(p["from"], p["to"] + 1):
            q = body[i]
            if q.get("artifact") or q["header"] or not q["text"]:
                continue
            pg = page(q["page"])
            if pg > BOOKMARK:               # hard gate: never emitted
                dropped += 1
                continue
            notes = [{"n": n, "p": npage[n]} for n in q["notes"]]
            # Stitch a wrapped line onto the paragraph it belongs to. The join
            # never crosses the passage boundary, so a hand-placed cut holds.
            if paras and prev_i is not None and body[prev_i].get("joins_next") \
                    and paras[-1]["i"] == prev_i:
                prev = paras[-1]
                prev["t"] = glue(prev["t"], q["text"])
                prev["n"].extend(notes)
                prev["i"] = i                    # so the next fragment can chain
                prev_i = i
                joined += 1
                continue
            paras.append({"i": i, "p": pg, "t": q["text"], "n": notes})
            prev_i = i
            kept += 1
        if not paras:
            continue
        out.append({
            "id": p["id"], "sec": p["section"], "label": p["label"],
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
