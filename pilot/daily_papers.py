"""New JEPA papers from arXiv, found daily and added only when the owner says so.

  python3 -B pilot/daily_papers.py collect      look for new papers (network, no key, no model)
  python3 -B pilot/daily_papers.py list         show the papers waiting
  python3 -B pilot/daily_papers.py add ID...    put waiting papers on the site
  python3 -B pilot/daily_papers.py skip ID...   drop waiting papers for good

Only catalogue/daily.json is written. arxiv.json and added.json are read and never changed.
"""
import http.client
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import catalogue
import collect
from evidence import squash

PAGE = 100
STATES = ("waiting", "added", "skipped")


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load():
    return collect.load(collect.DAILY) if collect.DAILY.exists() else {"searched": "", "papers": []}


def save(box):
    collect.save(collect.DAILY, box)


def having(state, box=None):
    return [p for p in (box or load())["papers"] if p["state"] == state]


def keys(pid, title="", doi=""):
    """What makes two records the same paper: the ID, the DOI or the title."""
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", (doi or "").strip().lower())
    return {k for k in (pid and "id:" + pid, doi and "doi:" + doi, squash(title) and "title:" + squash(title)) if k}


def known(box):
    seen = set()
    for r in collect.load(collect.HERE / "arxiv.json")["records"] + box["papers"]:
        seen |= keys(r["id"], r["title"], r.get("doi"))
    for r in collect.load(collect.ADDED)["papers"] + collect.load(collect.FOUND)["papers"]:
        seen |= keys(r["id"], r["title"], r["doi"]) | keys(r["arxiv"])
    for pid in [*collect.load(collect.SCREENED)["papers"], *collect.SAME_WORK]:
        seen |= keys(pid)
    return seen


def newest(start):
    # Fewer tries than a full capture, so a bad day at arXiv cannot hold up Latest.
    return catalogue.fetch(start, PAGE, order="descending", waits=(20, 45, None), timeout=60)


def search(box, fetch=newest):
    seen, fresh, start = known(box), [], 0
    while True:
        page = fetch(start)
        total = int(page.findtext("o:totalResults", namespaces=catalogue.NS))
        rows = [catalogue.record(e) for e in page.findall("a:entry", catalogue.NS)]
        if not rows:
            if start == 0 or start < total:
                raise ValueError("arXiv returned an empty page")
            return fresh
        before = len(fresh)
        for r in rows:
            if not collect.ARXIV_ID.fullmatch(r["id"]) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["submitted"]):
                raise ValueError(f'unexpected record {r["id"]!r}')
            mine = keys(r["id"], r["title"], r["doi"])
            if mine & seen or r["submitted"][:4] < collect.FIRST_YEAR:
                continue
            seen |= mine
            fresh.append(r)
        start += len(rows)
        if len(fresh) == before or start >= total:
            return fresh
        time.sleep(5)


def gather(fetch=newest):
    box = load()
    try:
        fresh = search(box, fetch)
    except (OSError, http.client.HTTPException, ET.ParseError, ValueError, TypeError, AttributeError) as error:
        print(f"arXiv search failed, nothing changed: {error}")
        return []
    stamp = now()
    fresh = [{**r, "found": stamp, "state": "waiting"} for r in fresh]
    save({"searched": stamp, "papers": box["papers"] + fresh})
    print(len(fresh), "new papers waiting for approval")
    return fresh


def mention(p, limit=400):
    """The first sentence of the abstract that names JEPA, cut around the term if it is very long."""
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z(\[$])", p["abstract"])
    line = next((s for s in parts if collect.TERM.search(s)), None)
    if line is None:
        line = p["title"] if collect.TERM.search(p["title"]) else parts[0]
    if len(line) <= limit:
        return line
    hit = collect.TERM.search(line)
    at = max(0, min((hit.start() if hit else 0) - limit // 2, len(line) - limit))
    return ("…" if at else "") + line[at:at + limit].strip() + ("…" if at + limit < len(line) else "")


def decide(ids, state):
    """Only waiting papers change, and the stored record is the one that goes live."""
    assert state in STATES[1:]
    box, done = load(), []
    for p in having("waiting", box):
        if p["id"] in ids:
            p["state"] = state
            if state == "added":
                p["added"] = now()
            done.append(p["id"])
    if done:
        save(box)
    return done


def main(argv):
    command, *ids = argv or [""]
    if command == "collect":
        gather()
    elif command == "list":
        for p in having("waiting"):
            print(f'{p["id"]}  {p["submitted"]}  {p["title"]}\n    {mention(p)}\n    https://arxiv.org/abs/{p["id"]}v{p["version"]}\n')
        print(len(having("waiting")), "waiting")
    elif command in ("add", "skip") and ids:
        done = decide(set(ids), "added" if command == "add" else "skipped")
        print(len(done), "changed")
        for pid in sorted(set(ids) - set(done)):
            print(pid, "is not waiting")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
