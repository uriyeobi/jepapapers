#!/usr/bin/env python3
"""One-shot owner-run scrape of https://jepa.wiki/talks/ into talks.json.

Needs network. Not scheduled. Re-run only to refresh the Guide catalogue snapshot.
"""
from __future__ import annotations

import json
import re
import urllib.request
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "talks.json"
INDEX = "https://jepa.wiki/talks/"
SECTIONS = ("Intro to JEPA", "Randall Balestriero", "Yann LeCun", "Other researchers")
TALK_LINK = re.compile(
    r'<a href="(/talks/([A-Za-z0-9_-]{11})/)">([^<]+)</a>\s*<br>\s*([^<\n]+)',
    re.I,
)
CHAPTER = re.compile(
    r'href="/talks/[^"]+#t=(\d+)"[^>]*>\s*<time>([^<]+)</time>\s*([^<]+)</a>',
    re.I,
)
NEXT_TALK = re.compile(r'<a href="/talks/[A-Za-z0-9_-]{11}/">')
DURATION = re.compile(r"^\d+:\d{2}(?::\d{2})?$")


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "jepapapers-pilot/fetch_talks"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("utf-8")


def parse_index(html: str) -> list[dict]:
    talks = []
    seen = set()
    for part in re.split(r"<h2[^>]*>", html, flags=re.I)[1:]:
        head = re.match(r"(.*?)</h2>", part, re.I | re.S)
        if not head:
            continue
        section = unescape(re.sub(r"<[^>]+>", "", head.group(1))).strip()
        if section not in SECTIONS:
            continue
        for match in TALK_LINK.finditer(part):
            href, yid, title, meta = match.groups()
            if yid in seen:
                continue
            seen.add(yid)
            title = unescape(title.strip())
            meta = unescape(re.sub(r"\s+", " ", meta).strip())
            start = match.end()
            nxt = NEXT_TALK.search(part, start)
            chunk = part[start : nxt.start() if nxt else len(part)]
            chapters = [
                {"t": int(cm.group(1)), "label": unescape(cm.group(3).strip())}
                for cm in CHAPTER.finditer(chunk)
            ]
            bits = [b.strip() for b in meta.split("·") if b.strip() and b.strip().lower() != "slides"]
            duration = next((b for b in reversed(bits) if DURATION.match(b)), "")
            byline = " · ".join(b for b in bits if b != duration) or meta.strip(" ·")
            if not duration or not byline:
                raise SystemExit(f"incomplete metadata for {yid}: {meta!r}")
            talks.append({
                "id": yid,
                "youtube_id": yid,
                "title": title,
                "byline": byline,
                "duration": duration,
                "section": section,
                "jepa_wiki_url": f"https://jepa.wiki{href}",
                "chapters": chapters,
            })
    return talks


def main() -> None:
    talks = parse_index(fetch(INDEX))
    if len(talks) < 40:
        raise SystemExit(f"expected ~51 talks, got {len(talks)}")
    OUT.write_text(json.dumps(talks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    by_section = {}
    for t in talks:
        by_section[t["section"]] = by_section.get(t["section"], 0) + 1
    print(f"Wrote {len(talks)} talks → {OUT}")
    for sec in SECTIONS:
        print(f"  {sec}: {by_section.get(sec, 0)}")


if __name__ == "__main__":
    main()
