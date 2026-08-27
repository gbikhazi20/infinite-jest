#!/usr/bin/env python3
"""Print a section's paragraph openings, for locating scene breaks.

Usage: python3 scan.py <section-index> [<section-index> ...] [--chars N]
"""
import json, sys

d = json.load(open("paragraphs.json"))["body"]
secs = {s["index"]: s for s in json.load(open("sections.json"))}
m = json.load(open("page_map.json"))["body"]


def page(e):
    return round(min(max(m["slope"] * e + m["intercept"], 3), 981))


def scan(idx, width):
    s = secs[idx]
    print(f"=== §{idx} {s['header'][:64]}  paras {s['first_para']}-{s['last_para']}"
          f"  your pp.{page(s['page_start'])}-{page(s['page_end'])} ===")
    for i in range(s["first_para"], s["last_para"] + 1):
        p = d[i]
        if p["header"] or not p["text"]:
            continue
        j = "\u21a9" if p.get("joins_next") else " "   # this line wraps into the next
        print(f"{i} {page(p['page'])} {len(p['text']):>4}{j}| {p['text'][:width]}")
    print()


if __name__ == "__main__":
    argv = sys.argv[1:]
    width = 40
    if "--chars" in argv:
        k = argv.index("--chars")
        width = int(argv[k + 1])
        del argv[k:k + 2]            # drop the flag AND its value
    args = [a for a in argv if not a.startswith("--")]
    for a in args:
        scan(int(a), width)
