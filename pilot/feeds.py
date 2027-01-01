"""Two Atom feeds: the items on Latest and the papers added most recently.

Callers pass only what the pages themselves show. Every time comes from the data, so the same data gives the same bytes.
"""
import re
from html import escape as h
from urllib.parse import quote
from xml.etree import ElementTree as ET

from layout import ADDRESS, FEEDS, SITE, when
from papers_page import author

ATOM = "http://www.w3.org/2005/Atom"
TAG = "tag:uriyeobi.github.io,2026:"       # never changes, even if the site moves: readers know entries by it
EMPTY = "2026-12-31T00:00:00Z"             # the time an empty feed carries
MOST = 50
BAD = re.compile("[\\x00-\\x08\\x0b\\x0c\\x0e-\\x1f\\ud800-\\udfff\\ufffe\\uffff]")


def stamp(s):
    return s if len(s) > 10 else s + "T00:00:00Z"


def clean(text):
    return BAD.sub("", text)


def add(parent, name, text=None, **attrs):
    node = ET.SubElement(parent, name, {k: clean(v) for k, v in attrs.items()})
    if text is not None:
        node.text = clean(text)
    return node


def feed(file, page, kind, entries):
    """entries: dicts with id, title, updated, link, authors, and either summary or content."""
    entries = sorted(entries, key=lambda e: (e["updated"], e.get("order", ""), e["id"]), reverse=True)
    root = ET.Element("feed", {"xmlns": ATOM})
    add(root, "id", TAG + kind)
    add(root, "title", f"{SITE}: {FEEDS[file]}", type="text")
    add(root, "updated", entries[0]["updated"] if entries else EMPTY)
    add(add(root, "author"), "name", SITE)
    add(root, "link", rel="self", type="application/atom+xml", href=ADDRESS + file)
    add(root, "link", rel="alternate", type="text/html", href=ADDRESS + page)
    for e in entries:
        node = add(root, "entry")
        add(node, "id", f'{TAG}{kind}/{quote(e["id"], safe="")}')
        add(node, "title", e["title"], type="text")
        add(node, "updated", e["updated"])
        add(node, "link", rel="alternate", type="text/html", href=e["link"])
        if e.get("related"):
            add(node, "link", rel="related", type="text/html", href=e["related"])
        for name in e["authors"]:
            add(add(node, "author"), "name", name)
        if "summary" in e:
            add(node, "summary", e["summary"], type="text")
        else:
            add(node, "content", e["content"], type="html")
    ET.indent(root)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def latest_feed(items):
    return feed("feed.xml", "news.html", "latest", [
        {"id": i["id"], "title": i["line"], "updated": stamp(i["shown"]), "order": i["date"], "link": i["url"],
         "authors": [i["source"]], "summary": f'Source: {i["source"]}'} for i in items])


def paper_entry(p):
    names = [author(a) for a in p["authors"] if a.strip()]
    source = f'https://arxiv.org/abs/{p["arxiv"]}' if p.get("arxiv") else p.get("source", "")
    source = source if source.startswith("https://") else ""
    body = f"<p>{h(', '.join(names))}</p>" if names else ""
    body += f'<p>First posted {when(p["submitted"][:10])}.'
    if source:
        body += f' <a href="{h(source)}">{"Read on arXiv" if p.get("arxiv") else "Read at the source"}</a>'
    return {"id": p["id"], "title": p["title"], "updated": stamp(p["added"]), "order": p["submitted"],
            "link": f'{ADDRESS}papers.html?paper={quote(p["id"], safe="")}', "related": source,
            "authors": names, "content": body + "</p>"}


def papers_feed(papers):
    entries = [paper_entry(p) for p in papers if p.get("recent")]
    entries.sort(key=lambda e: (e["updated"], e["order"], e["id"]), reverse=True)
    return feed("papers.xml", "papers.html", "papers", entries[:MOST])
