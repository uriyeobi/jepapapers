"""Find every paper about JEPA in arXiv, Semantic Scholar and OpenAlex (network, run by hand).

  python3 -B pilot/collect.py fetch [arxiv|s2|openalex]   save raw results in catalogue/work/collect/
  python3 -B pilot/collect.py merge                       merge duplicates into catalogue/found.json
  python3 -B pilot/collect.py packs 40                    write unscreened candidates for the readers
  python3 -B pilot/collect.py check screen-1.jsonl read-a-1.jsonl
  python3 -B pilot/collect.py settle                      settle screening outputs into catalogue/screened.json
  python3 -B pilot/collect.py add                         write the accepted papers to catalogue/added.json
  python3 -B pilot/collect.py uses 96                     write papers that still need a use label for the readers
  python3 -B pilot/collect.py settle-uses                 settle the use labels into catalogue/uses.json

Papers already in arxiv.json keep their pinned version and labels. Only new ones are screened.
OpenAlex works without a key as long as pages are numbered; its "cursor" paging needs one.
"""
import hashlib
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import date, datetime, timezone

import catalogue
from evidence import ROOT, require, squash

HERE = ROOT / "catalogue"
WORK = HERE / "work" / "collect"
FOUND, SCREENED, ADDED, USED, DAILY = (HERE / f"{n}.json" for n in ("found", "screened", "added", "uses", "daily"))
LAUNCH = "2026-12-29"      # the by-hand search behind the papers that were on the site at launch
TERM = re.compile(r"jepa|joint[- ‐‑–]?\s?embedding[- ]predicti(?:ve|on)", re.I)
ARXIV_ID = re.compile(r"(?<!\d)(\d{4}\.\d{4,5})(?!\d)")
FIRST_YEAR = "2022"      # JEPA was proposed in June 2022; older hits are other meanings
DECISIONS = ("include", "exclude", "hold")
USES = ("Robots and planning", "Medicine and biology", "Science and engineering", "Vision and video", "Language", "Audio",
        "Theory and training", "Others")

# The same work under an older title or another DOI, checked by title and authors. Left: dropped. Right: kept.
SAME_WORK = {
    "title-b31e0e88faef": "doi-10-31223-x56n4b", "doi-10-48448-3frp-5g57": "doi-10-1609-aaai-v40i45-41242",
    "title-ac588f3d5e4f": "2611.40377", "doi-10-5281-zenodo-25417230": "2612.43184", "title-1ce09a21a2f5": "2609.01551",
    "title-e997a49e4bf3": "2410.05203", "title-cc8c8f2441b8": "2509.24317", "title-ca9c973d2b8d": "doi-10-64898-2026-07-21-739810",
    "doi-10-3390-math14213846": "2607.26600", "title-52e9913118f1": "title-8075bda0b76a", "title-bd1fe0856623": "2604.01349",
}
SELF_POSTED = re.compile(r"zenodo|researchgate|rg\.2\.|figshare|philpapers|philsci|open science framework|osf", re.I)
PREPRINT = re.compile(r"arxiv|ssrn|research square|preprint|techrxiv|10\.36227|10\.21203|10\.2139|10\.20944|10\.26434|10\.31223", re.I)
NOT_A_VENUE = re.compile(r"universi|repository|aaltodoc|helda|\bhal\b|thes[ie]s|difusi|yorkspace|diva|alphaxiv|^libra$|rcaap|escholarship|authorea"
                         r"|infoscience|zaguan|instname|^volume|knowledge commons|policy research center|digital library|engrxiv", re.I)
MEETING = re.compile(r"conference|proceedings|symposium|congress|meeting|annual|lecture notes|knowledge discovery and data mining|sleepj"
                     r"|defense \+|world forum|findings of|with deep learning|^medical imaging$|social impact$|communications in computer"
                     r"|technology convergence", re.I)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def get(url):
    request = urllib.request.Request(url, headers={"User-Agent": "jepaandbeyond/1.0"})
    for wait in (5, 20, 60, None):
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return json.loads(response.read())
        except urllib.error.HTTPError as error:
            if error.code in (401, 402, 403) or wait is None:
                raise
        except (urllib.error.URLError, TimeoutError):
            if wait is None:
                raise
        time.sleep(wait)


# ---- One reader per index. Each returns (rows, complete?) ------------------

def row(source, title, abstract="", authors=(), when="", arxiv="", doi="", venue="", url="", pdf=""):
    doi = re.sub(r"^https?://(dx\.)?doi\.org/", "", (doi or "").strip().lower())
    arxiv = (ARXIV_ID.search(arxiv or "") or ARXIV_ID.search(doi if "arxiv" in doi else "") or [""])[0]
    return {"source": source, "title": " ".join((title or "").split()), "abstract": " ".join((abstract or "").split()),
            "authors": [a for a in authors if a], "date": when or "", "arxiv": arxiv,
            "doi": "" if "arxiv" in doi else doi, "venue": venue or "", "url": url or "", "pdf": pdf or ""}


def fetch_arxiv():
    rows, total = {}, None
    while total is None or len(rows) < total:
        before = len(rows)
        page = catalogue.fetch(before)
        total = int(page.findtext("o:totalResults", namespaces=catalogue.NS))
        for entry in page.findall("a:entry", catalogue.NS):
            r = catalogue.record(entry)
            rows[r["id"]] = {**row("arXiv", r["title"], r["abstract"], r["authors"], r["submitted"], r["id"], r["doi"],
                                   url=f'https://arxiv.org/abs/{r["id"]}'), "record": r}
        print("arXiv", len(rows), "of", total, flush=True)
        if len(rows) == before:
            break
        time.sleep(4)
    return list(rows.values()), len(rows) == total


def fetch_s2():
    fields = "title,abstract,externalIds,year,publicationDate,venue,authors,openAccessPdf,url"
    rows, token, total = [], "", 0
    while True:
        query = {"query": 'JEPA | "joint embedding predictive" | "joint embedding prediction"', "fields": fields}
        page = get("https://api.semanticscholar.org/graph/v1/paper/search/bulk?"
                   + urllib.parse.urlencode({**query, **({"token": token} if token else {})}))
        total = page["total"]
        for p in page.get("data") or []:
            ids = p.get("externalIds") or {}
            rows.append(row("Semantic Scholar", p["title"], p.get("abstract"), [a["name"] for a in p.get("authors") or []],
                            p.get("publicationDate") or str(p.get("year") or ""), ids.get("ArXiv", ""), ids.get("DOI", ""),
                            p.get("venue"), p.get("url"), (p.get("openAccessPdf") or {}).get("url")))
        print("Semantic Scholar", len(rows), "of", total, flush=True)
        token = page.get("token")
        if not token:
            return rows, len(rows) >= total
        time.sleep(3)


def fetch_openalex():
    rows, number, total = [], 1, None
    while total is None or (number - 1) * 200 < total:
        query = {"filter": 'title_and_abstract.search:JEPA|"joint embedding predictive"|"joint embedding prediction"',
                 "select": "id,doi,title,publication_date,authorships,primary_location,best_oa_location,abstract_inverted_index",
                 "per-page": 200, "page": number}
        try:
            page = get("https://api.openalex.org/works?" + urllib.parse.urlencode(query))
        except urllib.error.HTTPError as error:
            print(f"OpenAlex stopped ({error.code}) after {len(rows)} of {total}", flush=True)
            return rows, False
        total = page["meta"]["count"]
        for w in page["results"]:
            words = sorted((i, word) for word, at in (w.get("abstract_inverted_index") or {}).items() for i in at)
            place, best = w.get("primary_location") or {}, w.get("best_oa_location") or {}
            landing = " ".join(filter(None, (place.get("landing_page_url"), best.get("landing_page_url"))))
            rows.append(row("OpenAlex", w.get("title"), " ".join(word for _, word in words),
                            [a["author"].get("display_name") for a in w.get("authorships") or []], w.get("publication_date"),
                            landing if "arxiv.org" in landing else "", w.get("doi"), (place.get("source") or {}).get("display_name"),
                            place.get("landing_page_url") or w["id"], best.get("pdf_url")))
        print("OpenAlex", len(rows), "of", total, flush=True)
        number += 1
        time.sleep(1)
    return rows, len(rows) >= (total or 0)


FETCHERS = {"arxiv": fetch_arxiv, "s2": fetch_s2, "openalex": fetch_openalex}


def fetch(names):
    for name in names or FETCHERS:
        rows, complete = FETCHERS[name]()
        old = load(WORK / f"{name}.json") if (WORK / f"{name}.json").exists() else {"rows": []}
        if len(rows) < len(old["rows"]) and not complete:
            print(f"{name}: kept the earlier, larger capture of {len(old['rows'])}")
            continue
        save(WORK / f"{name}.json", {"captured": date.today().isoformat(), "complete": complete, "rows": rows})


# ---- Merging ---------------------------------------------------------------

def keys_of(r):
    title = squash(r["title"])
    return [k for k in (r["arxiv"] and "arxiv:" + r["arxiv"], r["doi"] and "doi:" + r["doi"],
                        len(title) >= 20 and "title:" + title) if k]


def merge_rows(rows):
    """Rows that share an arXiv ID, a DOI or a full title are one paper. arXiv details win."""
    parent = {}

    def find(k):
        while parent.setdefault(k, k) != k:
            k = parent[k]
        return k

    rows = [r for r in rows if keys_of(r)]
    for r in rows:
        first, *rest = keys_of(r)
        for k in rest:
            parent[find(k)] = find(first)
    groups = {}
    for r in rows:
        groups.setdefault(find(keys_of(r)[0]), []).append(r)
    order = {"arXiv": 0, "Semantic Scholar": 1, "OpenAlex": 2}
    papers = []
    for got in groups.values():
        got.sort(key=lambda r: order[r["source"]])
        first = lambda field: next((r[field] for r in got if r[field]), "")
        paper = {f: first(f) for f in ("title", "authors", "arxiv", "doi", "venue", "url", "pdf")}
        paper["authors"] = paper["authors"] or []
        # Prefer an abstract that shows the term, because some indexes store a cut-off one.
        texts = [r["abstract"] for r in got if r["abstract"]]
        paper["abstract"] = next((t for t in texts if TERM.search(t)), texts[0] if texts else "")
        paper["date"] = min((r["date"] for r in got if len(r["date"]) == 10), default=first("date"))
        paper["found_in"] = sorted({r["source"] for r in got}, key=order.get)
        paper["id"] = paper["arxiv"] or ("doi-" + re.sub(r"[^a-z0-9]+", "-", paper["doi"]).strip("-") if paper["doi"]
                                         else "title-" + hashlib.sha256(squash(paper["title"]).encode()).hexdigest()[:12])
        papers.append(paper)
    require(len({p["id"] for p in papers}) == len(papers), "two merged papers share an ID")
    return sorted(papers, key=lambda p: (p["date"], p["id"]))


def merge():
    captures = {name: load(WORK / f"{name}.json") for name in FETCHERS if (WORK / f"{name}.json").exists()}
    papers = merge_rows([r for c in captures.values() for r in c["rows"]])
    known = {r["id"] for r in load(HERE / "arxiv.json")["records"]}
    for p in papers:
        p["status"] = ("known" if p["id"] in known else
                       "before JEPA" if p["date"] and p["date"][:4] < FIRST_YEAR else
                       "candidate" if TERM.search(p["title"] + " " + p["abstract"]) else "term not visible")
    save(FOUND, {"captures": {n: {"date": c["captured"], "complete": c["complete"], "rows": len(c["rows"])}
                              for n, c in captures.items()}, "papers": papers})
    print(len(papers), "after merging;", dict(Counter(p["status"] for p in papers)))
    new = [p for p in papers if p["status"] == "candidate"]
    print(len(new), "to screen,", sum(bool(p["arxiv"]) for p in new), "of them on arXiv,",
          sum(not p["abstract"] for p in new), "without an abstract")


# ---- Screening new papers --------------------------------------------------

def packs(size):
    done = set(load(SCREENED)["papers"]) if SCREENED.exists() else set()
    todo = [p for p in load(FOUND)["papers"] if p["status"] == "candidate" and p["id"] not in done]
    for old in WORK.glob("screen-*.jsonl"):
        old.unlink()
    for i in range(0, len(todo), size):
        rows = [{k: p[k] for k in ("id", "title", "abstract", "venue", "date")} for p in todo[i:i + size]]
        (WORK / f"screen-{i // size + 1}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(len(todo), "papers in", -(-len(todo) // size), "packs")


def check_reading(reading, paper):
    pid = paper["id"]
    require(reading["decision"] in DECISIONS, f"{pid}: bad decision")
    require(reading["reason"].strip(), f"{pid}: missing reason")
    require(reading.get("use") in (USES if reading["decision"] == "include" else (None,)), f"{pid}: bad use")
    quote = squash(reading.get("quote") or "")
    require(len(quote) >= 4 and quote in squash(paper["title"] + " " + paper["abstract"]), f"{pid}: quote not in the record")


def check_file(pack, out):
    """Used by the readers themselves: every paper answered once, in order, with a real quote."""
    lines = lambda name: [json.loads(x) for x in (WORK / name).read_text(encoding="utf-8").splitlines() if x.strip()]
    papers, readings, bad = lines(pack), lines(out), 0
    require([p["id"] for p in papers] == [r["id"] for r in readings], "IDs differ from the pack, or are out of order")
    for paper, reading in zip(papers, readings):
        try:
            check_reading(reading, paper)
        except (ValueError, KeyError, AttributeError) as error:
            bad += 1
            print("fix:", paper["id"], error)
    print(f"{out}: {len(readings) - bad} of {len(papers)} fine")


def settle_screening(readings):
    """Two readers must agree. A disagreement is held, never guessed."""
    votes = {r["decision"] for r in readings}
    return votes.pop() if len(readings) >= 2 and len(votes) == 1 else "hold"


def settle():
    papers = {p["id"]: p for p in load(FOUND)["papers"]}
    got = {}
    for reader in ("a", "b"):
        for path in sorted(WORK.glob(f"read-{reader}-*.jsonl")):
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    r = json.loads(line)
                    check_reading(r, papers[r["id"]])
                    got.setdefault(r["id"], []).append({**r, "reader": reader})
    old = load(SCREENED)["papers"] if SCREENED.exists() else {}
    for pid, readings in got.items():
        require(len({r["reader"] for r in readings}) == len(readings), f"{pid}: the same reader answered twice")
        old[pid] = {"decision": settle_screening(readings), "readings": readings}
    save(SCREENED, {"rubric": "jepa-labels/1.1, decision only", "papers": old})
    pairs = [v["readings"] for v in old.values() if len(v["readings"]) == 2]
    same = sum(a["decision"] == b["decision"] for a, b in pairs)
    print(Counter(v["decision"] for v in old.values()), f"readers agreed on {same} of {len(pairs)}")


# ---- Accepted papers and what they are for ---------------------------------

def where(p):
    """What kind of place a paper came from. Only a named journal or meeting counts as published."""
    text = f'{p["venue"]} {p["doi"]}'
    if p["arxiv"]:
        return "No venue found"
    if SELF_POSTED.search(text):
        return "Self-posted"
    if not p["venue"] or PREPRINT.search(text) or re.search(r"rxiv", text, re.I) or NOT_A_VENUE.search(p["venue"]):
        return "No venue found"
    return ("Workshop" if re.search(r"workshop(?!/)", p["venue"], re.I) else "Conference" if MEETING.search(p["venue"]) else "Journal")


def add():
    """Accepted papers that the arXiv capture lacks. arxiv.json is not touched, so its pinned versions stay valid."""
    found, screened = {p["id"]: p for p in load(FOUND)["papers"]}, load(SCREENED)["papers"]
    raw = {r["arxiv"]: r["record"] for r in load(WORK / "arxiv.json")["rows"]}
    rows, undated = [], 0
    before = {p["id"]: p.get("added", LAUNCH) for p in load(ADDED)["papers"]} if ADDED.exists() else {}
    captured = max(c["date"] for c in load(FOUND)["captures"].values())
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")       # later than anything a visitor has seen
    for pid, seen in screened.items():
        p = found[pid]
        if seen["decision"] != "include" or pid in SAME_WORK:
            continue
        day = p["date"] or ""
        if not day:                        # nothing to place on a chart by month
            undated += 1
            continue
        day = day if len(day) == 10 else day[:4] + "-01-01"       # as the indexes themselves do when only a year is known
        rows.append({**{k: p[k] for k in ("id", "title", "authors", "abstract", "arxiv", "doi", "venue", "url", "pdf", "found_in")},
                     "date": day, "version": raw.get(pid, {}).get("version"), "where": where(p)})
        joined = before.get(pid, now)
        if joined != LAUNCH:               # papers from launch carry no date of their own
            rows[-1]["added"] = joined
    save(ADDED, {"captured": captured, "papers": rows})
    print(len(rows), "added;", dict(Counter(r["where"] for r in rows)), undated, "left out because no index gives a date")


def uses(size):
    """Papers with fewer than two use labels, or two that differ, go out again."""
    papers = {r["id"]: r for r in load(HERE / "arxiv.json")["records"]}
    labels = load(HERE / "labels.json")
    done = load(USED) if USED.exists() else {}
    papers = {i: r for i, r in papers.items() if labels[i]["decision"] == "include"}
    if DAILY.exists():                     # papers the owner added from the daily search
        papers.update({p["id"]: p for p in load(DAILY)["papers"] if p["state"] == "added"})
    papers.update({p["id"]: p for p in load(ADDED)["papers"]})
    todo = [p for i, p in papers.items() if not done.get(i, {}).get("use")]
    folder = WORK / "uses"
    folder.mkdir(parents=True, exist_ok=True)
    first = 1 + max([int(re.search(r"(\d+)", f.stem)[1]) for f in folder.glob("pack-*.jsonl")], default=0)
    for n, i in enumerate(range(0, len(todo), size), first):
        (folder / f"pack-{n}.jsonl").write_text("".join(
            json.dumps({k: p[k] for k in ("id", "title", "abstract")}, ensure_ascii=False) + "\n" for p in todo[i:i + size]), encoding="utf-8")
        print(f"pack-{n}.jsonl", len(todo[i:i + size]))


def settle_uses():
    """Two readers who agree, or two of three. Anything else stays unlabelled."""
    votes = {p: [r["use"] for r in v["readings"]] for p, v in load(SCREENED)["papers"].items() if v["decision"] == "include"}
    for path in sorted((WORK / "uses").glob("[abc]-*.jsonl")):
        for line in filter(str.strip, path.read_text(encoding="utf-8").splitlines()):
            r = json.loads(line)
            require(r["use"] in USES, f'{path.name}: {r["id"]}: bad use {r["use"]}')
            votes.setdefault(r["id"], []).append(r["use"])
    out = {}
    for pid, got in sorted(votes.items()):
        top, n = Counter(got).most_common(1)[0]
        out[pid] = {"use": top if n >= 2 else None, "votes": got}
    save(USED, out)
    pairs = [v["votes"] for v in out.values() if len(v["votes"]) >= 2]
    print(len(out), "papers;", sum(v["use"] is None for v in out.values()), "unsettled; first two readers agreed on",
          sum(v[0] == v[1] for v in pairs), "of", len(pairs), dict(Counter(v["use"] for v in out.values())))


def main(argv):
    command, *rest = argv or [""]
    if command == "fetch":
        fetch(rest)
    elif command == "merge":
        merge()
    elif command == "packs":
        packs(int(rest[0]) if rest else 40)
    elif command == "check":
        check_file(*rest)
    elif command == "settle":
        settle()
    elif command == "add":
        add()
    elif command == "uses":
        uses(int(rest[0]) if rest else 96)
    elif command == "settle-uses":
        settle_uses()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
