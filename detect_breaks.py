#!/usr/bin/env python3
"""Predict scene breaks from shifts in a passage's cast of proper nouns.

A scene change in this novel almost always changes who is on stage. Sliding a
window over a section and scoring how much the set of proper nouns turns over
at each paragraph boundary should therefore spike at real breaks.

NEGATIVE RESULT -- do not reuse. Validated against 101 hand-made passage
boundaries and it fails at both jobs:

  * locating breaks: 88% recall but 13% precision (516 predictions for 75 real
    breaks); at the best operating point precision only reaches 18%
  * deciding whether a section needs splitting: flags 25 of 26 sections and is
    completely insensitive to the threshold, because proper-noun turnover
    saturates at 1.0 nearly everywhere in this book

Kept only so the idea is not tried again. Scene breaks here have to be found by
reading.
"""
import json, re
from collections import Counter

WINDOW = 6          # paragraphs either side of a candidate boundary
STOP = set("""The A An And But For Nor Or So Yet In On At To Of It He She They We I You
His Her Their Its This That These Those There Here What When Where Why How Who Whom
Then Now Still Even Only Just Not No Yes If As By With From Was Were Is Are Be Been
Being Had Has Have Do Does Did Will Would Can Could Should May Might Must One Two
Three Four Five Six Seven Eight Nine Ten Mr Mrs Ms Dr St Because While After Before
Which Some Most Both All Each Every Another Other Same Such Very Much Many Any""".split())
PROPER = re.compile(r"\b([A-Z][a-zA-Z'’.]{2,})")


def cast(paras):
    """Proper nouns appearing in these paragraphs."""
    c = Counter()
    for t in paras:
        for w in PROPER.findall(t):
            w = w.rstrip(".'’")
            if w and w not in STOP:
                c[w] += 1
    return set(c)


def score_boundaries(texts, window=WINDOW):
    """For each internal boundary, how much the cast turns over across it."""
    out = []
    for i in range(1, len(texts)):
        before = cast(texts[max(0, i - window):i])
        after = cast(texts[i:i + window])
        if len(before) < 3 or len(after) < 3:
            out.append((i, 0.0)); continue
        j = len(before & after) / len(before | after)
        out.append((i, 1.0 - j))
    return out


def predict(texts, threshold=0.88, min_gap=8):
    """Local maxima above `threshold`, thinned so breaks aren't adjacent."""
    scored = score_boundaries(texts)
    picks = []
    for i, s in sorted(scored, key=lambda x: -x[1]):
        if s < threshold:
            break
        if all(abs(i - j) >= min_gap for j in picks):
            picks.append(i)
    return sorted(picks), dict(scored)


if __name__ == "__main__":
    body = json.load(open("paragraphs.json"))["body"]
    secs = {s["index"]: s for s in json.load(open("sections.json"))}
    ps = json.load(open("passages.json"))

    bysec = {}
    for p in ps:
        bysec.setdefault(p["section"], []).append(p)
    TOL = 3
    tp = fp = fn = 0
    multi = 0
    for idx, plist in sorted(bysec.items()):
        plist.sort(key=lambda p: p["from"])
        s = secs[idx]
        lo = plist[0]["from"]
        texts = [body[i]["text"] for i in range(lo, s["last_para"] + 1)]
        truth = [p["from"] - lo for p in plist[1:]]
        if truth:
            multi += 1
        pred, _ = predict(texts)
        used = set()
        for t in truth:
            hit = next((q for q in pred if abs(q - t) <= TOL and q not in used), None)
            if hit is not None:
                used.add(hit); tp += 1
            else:
                fn += 1
        fp += len([q for q in pred if q not in used])
    prec = tp / (tp + fp) if tp + fp else 0
    rec = tp / (tp + fn) if tp + fn else 0
    print(f"validated on {len(bysec)} hand-split sections ({multi} with >1 passage)")
    print(f"  true breaks {tp+fn} | predicted {tp+fp}")
    print(f"  hit {tp}, missed {fn}, spurious {fp}")
    print(f"  recall {rec:.0%}  precision {prec:.0%}   (tolerance +/-{TOL} paragraphs)")
