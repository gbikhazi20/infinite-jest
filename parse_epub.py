#!/usr/bin/env python3
"""Parse the Infinite Jest EPUB into a structured paragraph stream + section table.

The EPUB is a Calibre conversion of the 10th Anniversary ebook edition. It
preserves four things the plain-text version lost:

  * real paragraph boundaries (the .txt hard-wraps at ~130 chars)
  * 1438 monotonic page anchors (<a id="pN">), falling mid-paragraph
  * section headers, marked up as <b class="calibre4">
  * endnote markers, as <a href> links from the body into the notes files,
    with the note number as the leading integer of the link text

One thing it gets wrong: the conversion came through a paginated layout, and
roughly a fifth of its <p> elements are line-wrap fragments, not paragraphs
("...bowed to P.W.'s Jessica Pearlberg at 18" / "A-1 Singles 6-4, ..."). A
real paragraph end leaves a trailing space before </p>; a wrapped line ends
flush, usually mid-sentence. Fragments are NOT merged here -- passages.json
addresses paragraphs by index, so the stream must stay index-stable -- but
each is flagged `joins_next` so build_site.py can stitch them for display.

Writes paragraphs.json and sections.json.
"""
import glob, html, json, os, re, subprocess, tempfile

EPUB = "ij.epub"
SC = "\x00"          # sentinel marking an inlined page anchor
NOTE_FILES = {"index_split_018.html", "index_split_019.html",
              "index_split_020.html", "index_split_021.html"}
BOLD_COVERAGE = 0.8  # a header is bold across ~all of its paragraph


def strip(markup):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", markup)))


def is_header(inner, text):
    """True if this paragraph is (part of) a section header.

    Prose paragraphs occasionally carry a stray mid-paragraph <b>, so bold
    alone is not enough: the bold runs must cover most of the paragraph and
    the result must be upper-case dominant.
    """
    bold = "".join(strip(m) for m in
                   re.findall(r'<b class="calibre4">(.*?)</b>', inner, re.S))
    if not bold.strip() or not text:
        return False
    if len(bold.strip()) / len(text) < BOLD_COVERAGE:
        return False
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) / len(letters) > 0.9


CAPS_RUN_MAX = 130          # a header fragment is short
DATE_SIG = re.compile(r"Y\.?\s?D\.?\s?A\.?\s?U|YEAR OF|B\.S\.\s?19"
                      r"|JANUARY|FEBRUARY|MARCH|APRIL|MAY|JUNE|JULY|AUGUST"
                      r"|SEPTEMBER|OCTOBER|NOVEMBER|DECEMBER")
INLINE_HDR = re.compile(r"^(Year of the [A-Z][^:]{0,60}:)")


def is_caps_fragment(text):
    """Short, upper-case-dominant paragraph -- a candidate header fragment."""
    if not text or len(text) > CAPS_RUN_MAX:
        return False
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and sum(c.isupper() for c in letters) / len(letters) > 0.9


def mark_caps_headers(stream):
    """Flag runs of all-caps paragraphs that the bold test could not see.

    Some headers carry no bold markup at all, only capitals. But all-caps
    paragraphs also occur *inside* scenes as display text -- broadcast copy,
    signage, forms -- and those outnumber real headers roughly ten to one. A
    date or year signature somewhere in the run is what separates the two.
    """
    n, i = 0, 0
    while i < len(stream):
        if stream[i]["header"] or not is_caps_fragment(stream[i]["text"]):
            i += 1
            continue
        j = i
        while j < len(stream) and not stream[j]["header"] \
                and is_caps_fragment(stream[j]["text"]):
            j += 1
        run = " ".join(stream[k]["text"] for k in range(i, j))
        if DATE_SIG.search(run):
            for k in range(i, j):
                stream[k]["header"] = True
            n += 1
        i = j
    return n


def mark_inline_headers(stream):
    """Flag headers fused onto the front of an otherwise-prose paragraph.

    These cannot be split off without shifting every downstream paragraph
    index, so the paragraph stays whole and merely records that a section
    starts here.
    """
    n = 0
    for p in stream:
        m = INLINE_HDR.match(p["text"])
        if m and not p["header"]:
            p["inline_header"] = m.group(1)
            n += 1
    return n


def note_marks(inner, src_file, last):
    """Endnote numbers marked in this paragraph, via body -> notes links.

    The marker digits can sit anywhere in the link text and the conversion
    sometimes doubles them, so the number is not simply the leading integer.
    Markers are strictly increasing through the body (notes are numbered by
    first appearance and each is cited once), so `last` disambiguates: take the
    smallest candidate that advances the sequence.
    """
    out = []
    for m in re.finditer(r'<a href="([^"]*)">(.*?)</a>', inner, re.S):
        target = m.group(1).split("#")[0] or src_file
        if target not in NOTE_FILES:
            continue
        cands = sorted({int(d) for d in re.findall(r"\d+", strip(m.group(2)))})
        pick = next((c for c in cands if c > last[0]), None)
        if pick is not None:
            last[0] = pick
            out.append(pick)
    return out


TERMINAL = set(".!?\u2019\u201d\"')\u2026:;\u2014")   # . ! ? ' " ) ... : ; em-dash


def ends_open(raw):
    """True if this <p> looks like a wrapped line rather than a paragraph end.

    Calibre leaves a trailing space on real paragraph ends and none on lines
    broken by the source layout. Trailing space alone is not enough (dialogue
    lines lack it too), so a fragment must also lack terminal punctuation.
    """
    if not raw or raw.endswith((" ", "\xa0")):
        return False
    return raw.rstrip()[-1] not in TERMINAL


# Publisher's running head that leaked into the body text of the conversion.
ARTIFACT = re.compile(r"^(INFINITE JEST / LITTLE, BROWN|PAGE \d+$)")


def mark_artifacts(stream):
    """Flag non-text debris so downstream consumers can skip it (index-stable)."""
    n = 0
    for p in stream:
        if ARTIFACT.match(p["text"]):
            p["artifact"] = True
            n += 1
    return n


def mark_joins(stream):
    """Flag paragraphs that continue into the next one.

    Join when this paragraph ends open, or when the next begins lower-case
    (a wrap after an abbreviation like 'Comm. Ave.' or a spaced em-dash).
    Headers never join in either direction.
    """
    n = 0
    real = [p for p in stream if not p.get("artifact")]   # join across debris
    for a, b in zip(real, real[1:]):
        if a["header"] or b["header"] or not a["text"] or not b["text"]:
            continue
        if a.pop("_open", False) or b["text"][0].islower():
            a["joins_next"] = True
            n += 1
    for p in stream:
        p.pop("_open", None)
    return n


def paragraphs(root):
    stream, page, started, last = [], 0, False, [0]
    for fn in sorted(glob.glob(os.path.join(root, "index_split_0*.html"))):
        base = os.path.basename(fn)
        src = open(fn, encoding="utf-8", errors="replace").read()
        src = re.sub(r'<a id="p(\d+)">', lambda m: SC + m.group(1) + SC, src)
        for m in re.finditer(r"<p ([^>]*)>(.*?)</p>", src, re.S):
            inner = m.group(2)
            raw = strip(inner)
            text = re.sub(SC + r"\d+" + SC, "", raw).strip()
            unwrapped = html.unescape(re.sub(r"<[^>]+>", "", inner))
            unwrapped = re.sub(SC + r"\d+" + SC, "", unwrapped)
            hdr = is_header(inner, text)
            if not started:                      # skip copyright + foreword
                if not hdr:
                    continue
                started = True
            page_start = page
            seen = re.findall(SC + r"(\d+)" + SC, raw)
            if seen:
                page = int(seen[-1])
            stream.append({
                "file": base,
                "page": page_start or (int(seen[0]) if seen else 0),
                "header": hdr,
                "img": "<img" in inner,
                "notes": note_marks(inner, base, last),
                "text": text,
                "_open": ends_open(unwrapped),
            })
    return stream


def sections(body):
    """Merge runs of consecutive header paragraphs into one section."""
    secs, i = [], 0
    while i < len(body):
        if body[i]["header"]:
            parts, start = [], i
            while i < len(body) and (body[i]["header"] or not body[i]["text"]):
                if body[i]["text"]:
                    parts.append(body[i]["text"])
                i += 1
            secs.append({"header": " ".join(parts).strip(), "first_para": start})
        elif body[i].get("inline_header"):
            secs.append({"header": body[i]["inline_header"],
                         "first_para": i, "inline": True})
            i += 1
        else:
            i += 1
    for k, s in enumerate(secs):
        s["index"] = k + 1
        s["last_para"] = (secs[k + 1]["first_para"] if k + 1 < len(secs)
                          else len(body)) - 1
        span = body[s["first_para"]:s["last_para"] + 1]
        prose = [p for p in span if not p["header"]]
        s.update(page_start=span[0]["page"], page_end=span[-1]["page"],
                 paras=len(prose),
                 chars=sum(len(p["text"]) for p in prose),
                 notes=sorted({n for p in span for n in p["notes"]}))
    return secs


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["unzip", "-q", "-o", EPUB, "-d", tmp], check=True)
        stream = paragraphs(tmp)
    n_caps = mark_caps_headers(stream)
    n_inline = mark_inline_headers(stream)
    n_art = mark_artifacts(stream)
    n_joins = mark_joins(stream)
    cut = next((i for i, p in enumerate(stream)
                if p["text"].upper().startswith("NOTES AND ERRATA")), len(stream))
    body, notes = stream[:cut], stream[cut:]
    secs = sections(body)
    json.dump({"body": body, "notes": notes}, open("paragraphs.json", "w"))
    json.dump(secs, open("sections.json", "w"), indent=1)
    marked = sorted({n for p in body for n in p["notes"]})
    print(f"body paragraphs   {len(body)}")
    print(f"note paragraphs   {len(notes)}")
    print(f"sections          {len(secs)}  "
          f"(+{n_caps} caps-run, +{n_inline} inline headers recovered)")
    print(f"wrapped lines     {n_joins} paragraphs flagged joins_next")
    print(f"artifacts         {n_art} running-head fragments flagged")
    print(f"endnote markers   {len(marked)} distinct, range {marked[0]}..{marked[-1]}")
    print(f"missing note nums {[n for n in range(1, marked[-1] + 1) if n not in set(marked)]}")
    print(f"body pages        {body[0]['page']}..{body[-1]['page']}")
