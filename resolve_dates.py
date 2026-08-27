#!/usr/bin/env python3
"""Collapse each passage's date into one orderable key, and build the chronology.

Dates in passages.json come in several shapes, because that is how the book
gives them: a full day (YDAU-11-14), a month (YGLAD-11), a season
(BS-1963-winter), a bare year (YDAU), or nothing at all (a reference document).
They all have to sort into one sequence.

Sort key is (era, year, month, day). Unknown components sort to the END of
their bucket, so a day-precise passage precedes a vaguer one in the same year.

Writes the key, bucket and lane back into passages.json, and emits
chronology.json: the story-order spine the site renders its vertical axis from.
"""
import json, re

SEASON = {"winter": 1, "spring": 4, "summer": 7, "autumn": 10, "fall": 10}
UNKNOWN = 99            # sorts last within its bucket
BS, SUBSIDISED = 0, 1


def year_ordinals():
    y = json.load(open("years.json"))["subsidised"]
    out = {}
    for e in y:
        out[e["abbr"].replace(".", "")] = (e["ordinal"], e["abbr"])
    return out


ORD = year_ordinals()


def parse(date):
    """-> (key tuple, bucket label, lane) for one date string or None."""
    if not date:
        return (9, UNKNOWN, UNKNOWN, UNKNOWN), "No date", "undated"

    if date.startswith("BS"):
        m = re.match(r"BS-(\d{4})(?:-(\w+))?$", date)
        if m:
            yr, season = int(m.group(1)), m.group(2)
            mon = SEASON.get(season or "", UNKNOWN)
            label = f"B.S. {yr}" + (f", {season}" if season else "")
            return (BS, yr, mon, UNKNOWN), label, "timeline"   # year is determinate
        m = re.match(r"BS-(\w+)$", date)          # BS-spring, BS-earlier
        season = m.group(1) if m else None
        return ((BS, UNKNOWN, SEASON.get(season or "", UNKNOWN), UNKNOWN),
                "Before Subsidization, undated", "undated")

    m = re.match(r"([A-Z]+)(?:-(\d{2}|\w+))?(?:-(\d{2}))?$", date)
    if not m:
        raise ValueError(f"unparsed date: {date!r}")
    abbr, second, day = m.groups()
    if abbr not in ORD:
        raise ValueError(f"unknown year code: {abbr!r} in {date!r}")
    ordinal, pretty = ORD[abbr]
    mon, dy = UNKNOWN, UNKNOWN
    label = pretty
    if second and second.isdigit():
        mon = int(second)
        label = f"{pretty} {mon:02d}"
        if day:
            dy = int(day)
            label = f"{pretty} {mon:02d}-{dy:02d}"
    elif second:                                   # a season word
        mon = SEASON.get(second, UNKNOWN)
        label = f"{pretty} ({second})"
    # On the axis if we know at least the month; the lane is only for passages
    # with no position at all.
    lane = "timeline" if mon != UNKNOWN else "undated"
    return (SUBSIDISED, ordinal, mon, dy), label, lane


if __name__ == "__main__":
    ps = json.load(open("passages.json"))
    for p in ps:
        key, label, lane = parse(p["date"])
        # A passage the book pins to a day belongs on the timeline even if the
        # pinning was inferred rather than stated.
        if p["prec"] in ("day", "header", "inferred", "thread") and lane == "undated":
            lane = "timeline"
        p["span"] = ("day" if key[3] != UNKNOWN else
                     "month" if key[2] != UNKNOWN else "year")
        p["sort_key"], p["bucket"], p["lane"] = list(key), label, lane

    ps.sort(key=lambda p: (p["sort_key"], p["from"]))
    json.dump(ps, open("passages.json", "w"), indent=1)

    buckets = []
    for p in ps:
        if not buckets or buckets[-1]["bucket"] != p["bucket"]:
            buckets.append({"bucket": p["bucket"], "lane": p["lane"],
                            "sort_key": p["sort_key"], "passages": []})
        buckets[-1]["passages"].append(p["id"])
    json.dump(buckets, open("chronology.json", "w"), indent=1)

    tl = [b for b in buckets if b["lane"] == "timeline"]
    un = [b for b in buckets if b["lane"] == "undated"]
    print(f"{len(ps)} passages -> {len(buckets)} buckets "
          f"({len(tl)} on the timeline, {len(un)} undated)")
    print("\nSTORY ORDER (timeline buckets):")
    for b in tl:
        w = {"day": "|", "month": "====", "year": "========"}[
            "day" if b["sort_key"][3] != UNKNOWN else
            "month" if b["sort_key"][2] != UNKNOWN else "year"]
        print(f"  {b['bucket']:<28} {len(b['passages']):>3} passages  {w}")
    print("\nUNDATED:")
    for b in un:
        print(f"  {b['bucket']:<28} {len(b['passages']):>3} passages")
