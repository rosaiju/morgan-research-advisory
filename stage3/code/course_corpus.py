"""Stage 3 Step 3: course-material passages from "Open Data Structures (Java edition)" by Pat Morin (CC BY 2.5 CA).

Input: pdftotext output of the official PDF (/data/stage3/course_source/text/ods-java.txt).
1. The table of contents gives every numbered heading (chapter.section[.subsection] + title).
2. In the body (after the table of contents), each heading is found as a line equal to "<number> <title>"
   (pdftotext sometimes puts number and title on separate lines; both forms are accepted), in book order.
3. Cleaning inside a section: drop page-number lines, running heads ("§2.1", chapter / section titles repeated as page
   heads), and figure-label debris (lines of 1-2 characters). Everything else is kept, including code.
4. Each section is one "article". It is chunked with the FROZEN Stage 2D rule: words = text.split(); n = ceil(len/200);
   n consecutive near-equal parts (<= 200 words each). Passage id "ods-<section number>-<part>"; title
   "Open Data Structures §<number> <section title>"; contents = title + newline + text (exactly the Wikipedia format).
Front matter before chapter 1 and the index/bibliography after the last chapter are left out.

    python3 -I course_corpus.py <ods-java.txt> <out_dir>
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from pathlib import Path

WORDS = 200
TOC_RX = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,2})\s+(.+?)\s*(?:\.\s*)+\s*\d*\s*$")
CH_TOC_RX = re.compile(r"^(\d{1,2})\s+([A-Z].+?)\s+\d+\s*$")


def split_words(words: list[str], size: int = WORDS) -> list[list[str]]:
    """Frozen Stage 2D rule (chunk_wiki.split_words): n = ceil(len/size) near-equal consecutive parts."""
    n = max(1, math.ceil(len(words) / size))
    q, r = divmod(len(words), n)
    out, i = [], 0
    for k in range(n):
        s = q + (1 if k < r else 0)
        out.append(words[i:i + s])
        i += s
    return out


def toc_entries(lines: list[str]) -> tuple[list[tuple[str, str]], int]:
    """(number, title) of every numbered ToC entry, in order; and the index of the last ToC line."""
    ents, last = [], 0
    for i, l in enumerate(lines[:1600]):
        m = TOC_RX.match(l.strip())
        if m and "." in l and ". ." in l:
            ents.append((m.group(1), re.sub(r"\s+", " ", m.group(2)).strip(" .")))
            last = i
    return ents, last


def find_headings(lines: list[str], ents: list[tuple[str, str]], start: int) -> list[tuple[int, str, str]]:
    """Body line index of each heading, searched in order after `start`."""
    found, pos = [], start
    for num, title in ents:
        hit = None
        for j in range(pos, len(lines)):
            s = lines[j].strip()
            if s == f"{num} {title}":
                hit = j
                break
            rest = s[len(num) + 1:]
            if s.startswith(num + " ") and len(rest) >= 12 and title.startswith(rest) and ". ." not in s:
                hit = j  # title wrapped onto the next line
                break
            if s == num and j + 1 < len(lines):  # number and title on separate lines (subsections)
                nxt = [x.strip() for x in lines[j + 1:j + 8] if x.strip()]
                if title in nxt[:4]:
                    hit = j
                    break
        if hit is not None:
            found.append((hit, num, title))
            pos = hit + 1
    return found


def clean(block: list[str], heads: set[str]) -> str:
    out = []
    for l in block:
        s = l.strip()
        if not s or re.fullmatch(r"\d{1,3}", s) or re.fullmatch(r"§\d+(\.\d+)*", s) or len(s) <= 2 or s in heads:
            continue
        out.append(s)
    return " ".join(" ".join(out).split())


def main() -> None:
    src, outd = Path(sys.argv[1]), Path(sys.argv[2])
    lines = src.read_text(encoding="utf-8").replace("\f", "\n").split("\n")
    ents, toc_end = toc_entries(lines)
    # chapter titles (for running heads) from the ToC "Contents" chapter lines
    chapters = {}
    for l in lines[:toc_end + 5]:
        m = CH_TOC_RX.match(l.strip())
        if m and ". ." not in l:
            chapters[m.group(1)] = m.group(2).strip()
    heads = {t for _, t in ents} | set(chapters.values()) | {"Contents", "Bibliography", "Index"}
    hs = find_headings(lines, ents, toc_end + 1)
    # body ends at the bibliography
    end = next((i for i in range(hs[-1][0], len(lines)) if lines[i].strip() == "Bibliography"), len(lines))
    passages, sections = [], []
    for k, (li, num, title) in enumerate(hs):
        nxt = hs[k + 1][0] if k + 1 < len(hs) else end
        text = clean(lines[li + 1:nxt], heads)
        if title in text[:len(title) + 5]:
            text = text[len(title):].strip()
        words = text.split()
        sections.append({"number": num, "title": title, "words": len(words), "line": li})
        if not words:
            continue
        for p, part in enumerate(split_words(words)):
            t = f"Open Data Structures §{num} {title}"
            passages.append({"id": f"ods-{num}-{p}", "contents": t + "\n" + " ".join(part), "section": num,
                             "section_title": title, "source_file": "ods-java.pdf", "n_words": len(part)})
    outd.mkdir(parents=True, exist_ok=True)
    (outd / "collection").mkdir(exist_ok=True)
    with (outd / "collection" / "passages.jsonl").open("w", encoding="utf-8") as f:
        for p in passages:
            f.write(json.dumps({"id": p["id"], "contents": p["contents"]}, ensure_ascii=False) + "\n")
    with (outd / "passages_meta.jsonl").open("w", encoding="utf-8") as f:
        for p in passages:
            f.write(json.dumps(p, ensure_ascii=False) + "\n")
    stats = {"source": str(src), "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest(),
             "toc_entries": len(ents), "headings_found": len(hs), "missing_headings": [f"{n} {t}" for n, t in ents if (n, t) not in {(a, b) for _, a, b in hs}],
             "sections_with_text": sum(1 for s in sections if s["words"]), "passages": len(passages),
             "words": sum(p["n_words"] for p in passages), "max_words": max(p["n_words"] for p in passages),
             "min_words": min(p["n_words"] for p in passages), "chunk_rule": "frozen Stage 2D rule, 200 words",
             "collection_sha256": hashlib.sha256((outd / "collection" / "passages.jsonl").read_bytes()).hexdigest()}
    (outd / "CORPUS_STATS.json").write_text(json.dumps({**stats, "sections": sections}, indent=1))
    print(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
