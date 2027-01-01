import contextlib
import io
import unittest
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from bs4 import BeautifulSoup

import build_site
import collect
import daily_papers
import feeds
import news
from evidence import ROOT, approved, read
from layout import ADDRESS

NS = {"a": feeds.ATOM}
TIME = r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$"
ODD = 'Q&A <b>"quoted"</b> \'single\' $x_i \\le \\frac{1}{2}$ &amp; ]]> é'


def text(node, path):
    return node.findtext("/".join("a:" + p for p in path.split("/")), namespaces=NS)


def entries(data):
    return ET.fromstring(data).findall("a:entry", NS)


def ids(data):
    return [text(e, "id").rsplit("/", 1)[1] for e in entries(data)]


def story(n, days=1, shown="2027-01-02T10:00:00Z", ok=True, **more):
    i = news.item(f"https://site{n}.example/post?a=1&b=2", (date.today() - timedelta(days=days)).isoformat(), f"RAW TITLE {n}", f"PRIVATE NOTE {n}")
    i.update({"line": f"Line number {n}.", **more})
    if ok:
        i.update(approved=news.digest(i), shown=shown)
    return i


def paper(n, **more):
    return {"id": f"9912.{n:05d}", "arxiv": f"9912.{n:05d}", "title": f"Paper {n}", "authors": ["Doe, Jane", "John Roe"], "abstract": "ABSTRACT TEXT",
            "submitted": "2026-12-01", "added": "2027-01-02T10:00:00Z", "recent": True, "source": f"https://arxiv.org/abs/9912.{n:05d}v1", **more}


class FeedTests(unittest.TestCase):
    def valid(self, data):
        root = ET.fromstring(data)
        self.assertEqual(root.tag, f"{{{feeds.ATOM}}}feed")
        self.assertTrue(text(root, "author/name"))
        for node in (root, *entries(data)):
            self.assertTrue(text(node, "id").startswith("tag:uriyeobi.github.io,2026:"))
            self.assertNotIn("jepaandbeyond", text(node, "id"))
            self.assertTrue(text(node, "title"))
            self.assertRegex(text(node, "updated"), TIME)
            for link in node.findall("a:link", NS):
                self.assertTrue(link.get("href").startswith("https://"))
        times = [text(e, "updated") for e in entries(data)]
        self.assertEqual(times, sorted(times, reverse=True))
        self.assertEqual(len(set(ids(data))), len(times))
        return root

    def test_empty_feeds_are_valid(self):
        for data in (feeds.latest_feed([]), feeds.papers_feed([paper(1, recent=False, added="2026-12-24")])):
            self.valid(data)
            self.assertEqual(entries(data), [])

    def test_odd_characters_survive(self):
        e = entries(feeds.latest_feed([story(1, line=ODD, source=ODD)]))[0]
        self.assertEqual((text(e, "title"), text(e, "author/name")), (ODD, ODD))
        e = entries(feeds.papers_feed([paper(1, title=ODD, authors=[ODD])]))[0]
        self.assertEqual((text(e, "title"), text(e, "author/name")), (ODD, ODD))
        self.assertEqual(BeautifulSoup(text(e, "content"), "html.parser").p.text, ODD)
        self.assertEqual(text(entries(feeds.latest_feed([story(1, line="a\x0bb")]))[0], "title"), "ab")

    def test_newest_on_the_site_comes_first(self):
        old_post = story(1, days=20, shown="2027-01-05T00:00:00Z")
        new_post = story(2, days=1, shown="2027-01-02T00:00:00Z")
        self.assertEqual(ids(feeds.latest_feed([new_post, old_post])), [old_post["id"], new_post["id"]])
        many = [paper(n, added=f"2027-01-{n % 28 + 1:02d}T{n // 28:02d}:00:00Z") for n in range(60)]
        data = feeds.papers_feed(many)
        self.valid(data)
        self.assertEqual(len(ids(data)), 50)
        self.assertNotIn(many[0]["id"], ids(data))

    def test_entries_hold_only_what_they_should(self):
        i = story(1)
        data = feeds.latest_feed([i])
        e = entries(data)[0]
        self.assertEqual(text(e, "id"), f"tag:uriyeobi.github.io,2026:latest/{i['id']}")
        self.assertEqual(e.find("a:link", NS).get("href"), i["url"])
        self.assertIn(i["source"], text(e, "summary"))
        self.assertNotIn(b"RAW TITLE", data)
        self.assertNotIn(b"PRIVATE NOTE", data)
        data = feeds.papers_feed([paper(1)])
        e = entries(data)[0]
        self.assertEqual({l.get("rel"): l.get("href") for l in e.findall("a:link", NS)},
                         {"alternate": ADDRESS + "papers.html?paper=9912.00001", "related": "https://arxiv.org/abs/9912.00001"})
        self.assertIn("Jane Doe, John Roe", text(e, "content"))
        self.assertIn("First posted 1 Dec 2026", text(e, "content"))
        self.assertNotIn(b"ABSTRACT", data)

    def test_ids_survive_a_rename(self):
        i, p = story(1), paper(1)
        before = [ET.fromstring(d) for d in (feeds.latest_feed([i]), feeds.papers_feed([p]))]
        with mock.patch.object(feeds, "ADDRESS", "https://example.org/other/"):
            after = [ET.fromstring(d) for d in (feeds.latest_feed([i]), feeds.papers_feed([p]))]
        for a, b in zip(before, after):
            self.assertEqual((text(a, "id"), text(a, "entry/id")), (text(b, "id"), text(b, "entry/id")))

    def test_the_build_leaves_out_what_is_not_shown(self):
        held = sorted({p["id"] for p in read(ROOT / "screening.json")} - {p["id"] for p in approved()})
        good = story(1)
        edited = dict(story(2), line="Edited after approval.")
        box = {"collected": "", "items": [good, edited, story(3, ok=False), story(4, ok=False, skipped=True), story(5, days=45)]}
        with TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(collect, "DAILY", Path(tmp) / "daily.json"), mock.patch.object(news, "load", lambda: box):
            daily_papers.gather(lambda start=0: ET.fromstring((ROOT / "fixtures" / "arxiv_page.xml").read_bytes()))
            daily = daily_papers.load()
            record = read(collect.HERE / "arxiv.json")["records"]
            for r in record:
                if r["id"] in held:
                    daily["papers"].append({**daily["papers"][0], "id": r["id"], "title": r["title"]})
            daily_papers.save(daily)
            daily_papers.decide({"9912.00001", *held}, "added")
            daily_papers.decide({"9912.00002"}, "skipped")
            one, two = Path(tmp) / "one", Path(tmp) / "two"
            build_site.build(one)
            build_site.build(two)
            latest, papers = (one / "feed.xml").read_bytes(), (one / "papers.xml").read_bytes()
            self.assertEqual(latest, (two / "feed.xml").read_bytes())
            self.assertEqual(papers, (two / "papers.xml").read_bytes())
        self.valid(latest)
        self.valid(papers)
        self.assertEqual(ids(latest), [good["id"]])
        self.assertNotIn(b"PRIVATE NOTE", latest)
        self.assertIn("9912.00001", ids(papers))
        self.assertFalse({"9912.00002", "9912.00003", "9912.00004", *held} & set(ids(papers)))
