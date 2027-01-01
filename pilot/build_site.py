"""Build the site from checked records: Home, Papers, Latest and Methods.

  python3 -B pilot/build_site.py
"""
import hashlib
import json
import shutil
from pathlib import Path
from datetime import datetime, timezone
from tempfile import TemporaryDirectory


import code_links
import collect
import daily_papers
import feeds
import front_page
import guesses
import layout
import news_page
from evidence import ROOT, approved, approved_cards, approved_guide, read
from labels import catalogue
from layout import lost_page, moved_page
from methods_page import methods_page
from news import LAUNCH, latest, load_views
from papers_page import NO_DATA, OTHER, PAGE, paper_page, papers_page, payload
from plain_text import detex
from questions import approved_questions

OUTPUT = ROOT / "preview"
ASSETS = ("app.js", "follow.js", "visit.js", "front.css", "front.js", "styles.css", "share.png", "icon.svg")


def connect(papers, questions):
    """Attach cleared questions to each paper."""
    by_id = {p["id"]: p for p in papers}
    for p in papers:
        p["open_questions"] = []
    for q in questions:
        labels = {s["id"]: s["label"] for s in q["sides"]}
        for item in q["evidence"]:
            if item["paper"] in by_id:
                by_id[item["paper"]]["open_questions"].append((q["id"], q["short"], labels[item["side"]]))


def combine(data, reviewed):
    """Attach approved question cards and display-time plain text without changing sources."""
    notes = {p["id"]: p for p in reviewed}
    cards = approved_cards(reviewed)
    papers = []
    for record in data["papers"]:
        p = dict(record, arxiv=record["id"], place="arXiv", source=f'https://arxiv.org/abs/{record["id"]}v{record["version"]}',
                 pdf=f'https://arxiv.org/pdf/{record["id"]}v{record["version"]}')
        note = notes.get(p["id"])
        if note:
            p.update({k: note[k] for k in ("name", "title", "authors", "submitted", "version", "source", "pdf", "reviewed")})
        card = cards.get(p["id"])
        if card:
            p["question"], p["bullets"] = card["question"], card["bullets"]
        # Display-time plain text: strip common LaTeX from titles and abstracts.
        p["title"], p["abstract"] = detex(p["title"]), detex(p["abstract"])
        if p.get("modality_detail"):
            p["modality_detail"] = [{**f, "quote": detex(f.get("quote", ""))} for f in p["modality_detail"]]
        p["modalities"] = [NO_DATA if m == "Not stated" else m for m in p["modalities"]]
        papers.append(p)
    return papers


SHORT = {"Zenodo (CERN European Organization for Nuclear Research)": "Zenodo", "SSRN Electronic Journal": "SSRN",
         "Social Science Research Network": "SSRN", "PhilPapers (PhilPapers Foundation)": "PhilPapers"}


def title_only(r):
    """A few index records run the abstract into the title."""
    start = r["abstract"][:40]
    at = r["title"].find(start) if len(start) == 40 else -1
    return r["title"][:at].strip() if at > 20 else r["title"]


def added_modalities():
    path = ROOT / "catalogue" / "added_modalities.json"
    return read(path) if path.exists() else {}


def fulltext_data():
    path = ROOT / "catalogue" / "fulltext_data.json"
    return read(path) if path.exists() else {}


def apply_fulltext_data(papers):
    """Full-text data labels replace abstract-only labels when the reading settled."""
    labels = fulltext_data()
    for p in papers:
        row = labels.get(p["id"], {})
        if row.get("status") in ("agreed", "settled") and row.get("data"):
            p["modalities"] = row["data"]
            p.pop("unlabeled", None)
    return papers


def daily_rows(taken, daily):
    """Papers the owner added from the daily search. A record from the by-hand process wins."""
    seen = set().union(*(daily_papers.keys(r["id"], r["title"], r.get("doi")) for r in taken)) if daily else set()
    return [{"id": r["id"], "arxiv": r["id"], "title": r["title"], "abstract": r["abstract"], "authors": r["authors"],
             "date": r["submitted"], "version": r["version"], "where": "No venue found", "venue": "", "doi": r["doi"],
             "url": "", "pdf": "", "added": r["added"], "chosen": True}
            for r in daily if not daily_papers.keys(r["id"], r["title"], r["doi"]) & seen]


def joined(papers, first, daily):
    """When each paper joined the site. Papers from the two launch searches keep those dates."""
    stamps = {}
    for r in daily:
        for k in daily_papers.keys(r["id"], r["title"], r["doi"]):
            stamps[k] = r["added"]
    for p in papers:
        p["added"] = next((stamps[k] for k in sorted(daily_papers.keys(p["id"], p.get("raw_title", p["title"]), p.get("doi"))) if k in stamps),
                          p.get("joined") or first)
        p["recent"] = p["added"][:10] > collect.LAUNCH or len(p["added"]) > 10
    return papers


def added_papers(extra=()):
    """Accepted papers from outside the first arXiv capture."""
    labels = added_modalities()
    rows = []
    for r in [*read(ROOT / "catalogue" / "added.json")["papers"], *extra]:
        name = " ".join(detex(r["venue"]).split())
        published = r["where"] in ("Conference", "Workshop", "Journal")
        place = "arXiv" if r["arxiv"] else "Zenodo" if "zenodo" in r["doi"] else "ResearchGate" if r["doi"].startswith("10.13140") else SHORT.get(name, "")
        link = (f'https://arxiv.org/abs/{r["arxiv"]}' + (f'v{r["version"]}' if r["version"] else "") if r["arxiv"]
                else f'https://doi.org/{r["doi"]}' if r["doi"] else r["url"].replace("http://", "https://"))
        pdf = link.replace("/abs/", "/pdf/") if r["arxiv"] else r["pdf"] if r["pdf"].startswith("https://") else ""
        settled = labels.get(r["id"], {})
        labeled = settled.get("status") in ("agreed", "settled") and settled.get("data")       # the rest count as Other, and Methods says how many
        rows.append({"id": r["id"], "arxiv": r["arxiv"], "title": detex(title_only(r)), "abstract": detex(r["abstract"]) or "No abstract in the indexes.",
                     "authors": r["authors"], "submitted": r["date"], "version": r["version"], "where": r["where"],
                     "venue": {"label": name, "kind": r["where"]} if published else None,
                     "joined": r.get("added", collect.LAUNCH), "chosen": r.get("chosen", False), "raw_title": r["title"], "doi": r["doi"],
                     "place": place or (PAGE if published or not name else name), "source": link, "pdf": pdf, "modalities": labeled or [OTHER], **({} if labeled else {"unlabeled": True})})
    return rows


def label_uses(papers):
    uses = read(ROOT / "catalogue" / "uses.json")
    for p in papers:
        use = uses.get(p["id"], {}).get("use") or "Others"
        p["no_use"] = not uses.get(p["id"], {}).get("use")
        p["use"] = "Others" if use in ("Other uses", "Readers disagreed") else use


def build(output=OUTPUT):
    claim = front_page.load()
    reviewed = approved()
    guide = approved_guide()
    held = {p["id"] for p in read(ROOT / "screening.json")} - {p["id"] for p in reviewed}
    data = catalogue(reviewed, held)
    box = daily_papers.load()
    daily = daily_papers.having("added", box)
    extra = daily_rows(read(ROOT / "catalogue" / "arxiv.json")["records"] + read(ROOT / "catalogue" / "added.json")["papers"], daily)
    papers = joined(apply_fulltext_data(combine(data, reviewed) + added_papers(extra)), data["captured"][:10], daily)
    data["daily"] = box["searched"][:10]
    data["today"] = datetime.now(timezone.utc).date().isoformat()
    layout.CREDIT = "Mostly read and labelled by AI" if extra else "Read and labelled by AI"
    papers.sort(key=lambda p: (p["submitted"], p["id"]), reverse=True)
    label_uses(papers)
    records = {r["id"]: r for r in read(ROOT / "catalogue" / "arxiv.json")["records"]}
    for row in [*read(ROOT / "catalogue" / "added.json")["papers"], *daily]:
        records.setdefault(row["id"], row)
    code_links.attach(papers, records)
    data["searched"] = read(ROOT / "catalogue" / "added.json")["captured"]
    first_capture = {p["id"] for p in data["papers"]}
    questions = approved_questions()
    news, views = latest(), load_views()
    news = [{"shown": LAUNCH, **i} for i in news]
    data["visit"] = layout.visit_script([i["shown"] for i in news], [p["added"] for p in papers])
    deck = guesses.check()
    connect(papers, questions)
    papers_by_id = {p["id"]: p for p in papers}
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "site"
        (stage / "paper").mkdir(parents=True)
        (stage / "assets").mkdir()
        for name in ASSETS:
            shutil.copyfile(ROOT / "assets" / name, stage / "assets" / name)
        (stage / "pictures").mkdir()
        for shot in filter(None, map(news_page.picture, news)):
            shutil.copyfile(ROOT / shot, stage / shot)
        for avatar in list((ROOT / "pictures").glob("avatar-*.jpg")) + list((ROOT / "pictures").glob("icon-*.jpg")):
            shutil.copyfile(avatar, stage / "pictures" / avatar.name)
        for name, html in (
            ("index", front_page.page(claim, questions, papers_by_id, news, deck, views, data["visit"])),
            ("playground", moved_page()),
            ("404", lost_page()),
            ("news", news_page.page(news, data["visit"])),
            ("papers", papers_page(papers, data, questions)),
            ("methods", methods_page(papers, data)),
        ):
            (stage / f"{name}.html").write_text(html, encoding="utf-8")
        (stage / "feed.xml").write_bytes(feeds.latest_feed(news))
        (stage / "papers.xml").write_bytes(feeds.papers_feed(papers))
        records = json.dumps(payload(papers, guide, data), ensure_ascii=False, separators=(",", ":"))
        (stage / "assets" / "papers.js").write_text(f"window.JEPA={records};\n", encoding="utf-8")
        for p in papers:
            if p["id"] not in first_capture:       # only the first capture ever had pages of its own
                continue
            (stage / "paper" / f'{p["id"]}.html').write_text(paper_page(p), encoding="utf-8")
        # A content hash in each asset link stops browsers from reusing an older copy.
        marks = {name: hashlib.sha256((stage / "assets" / name).read_bytes()).hexdigest()[:10]
                 for name in (*ASSETS, "papers.js")}
        for page in stage.rglob("*.html"):
            html = page.read_text(encoding="utf-8")
            for name, mark in marks.items():
                html = html.replace(f'assets/{name}"', f'assets/{name}?v={mark}"')
            page.write_text(html, encoding="utf-8")
        (stage / "site_papers.json").write_text(json.dumps({"papers": reviewed}, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        previous = Path(tmp) / "previous"
        if output.exists():
            output.rename(previous)
        try:
            stage.rename(output)
        except OSError:
            if previous.exists():
                previous.rename(output)
            raise
    return len(papers)


if __name__ == "__main__":
    print(f"Built {build()} papers → {OUTPUT}")
