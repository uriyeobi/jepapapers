import contextlib
import io
import json
import unittest
import urllib.error
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from bs4 import BeautifulSoup

import build_site
import catalogue
import collect
import daily_papers
import latest_issue
import papers_page
from evidence import ROOT, read

PAGE = ROOT / "fixtures" / "arxiv_page.xml"
A, B, C, D = (f"9912.0000{n}" for n in range(1, 5))


def page(start=0):
    return ET.fromstring(PAGE.read_bytes())


class DailyTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.dir = Path(work.name)
        for patch in (mock.patch.object(collect, "DAILY", self.dir / "daily.json"),
                      mock.patch.object(collect, "WORK", self.dir / "work"),
                      mock.patch("time.sleep"),
                      mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network in tests"))):
            patch.start()
            self.addCleanup(patch.stop)
        quiet = contextlib.redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def ids(self, state):
        return [p["id"] for p in daily_papers.having(state)]

    def test_only_unknown_papers_are_kept(self):
        before = [(collect.HERE / n).read_bytes() for n in ("arxiv.json", "added.json")]
        daily_papers.gather(page)
        self.assertEqual(self.ids("waiting"), [A, B, C, D])
        first = daily_papers.having("waiting")[0]
        self.assertEqual(first["version"], 1)
        self.assertRegex(first["found"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        daily_papers.decide({A}, "skipped")
        daily_papers.decide({C}, "added")
        self.assertEqual(daily_papers.gather(page), [])
        self.assertEqual(daily_papers.decide({A}, "added"), [])       # skipped stays skipped
        self.assertEqual(self.ids("skipped"), [A])
        self.assertEqual(before, [(collect.HERE / n).read_bytes() for n in ("arxiv.json", "added.json")])

    def test_search_stops_after_a_page_with_nothing_new(self):
        asked = []
        def endless(start):
            asked.append(start)
            got = page()
            got.find("o:totalResults", catalogue.NS).text = "9999"
            return got
        daily_papers.gather(endless)
        self.assertEqual(asked, [0, 11])

    def test_a_newer_version_does_not_replace_the_listed_record(self):
        daily_papers.gather(page)
        newer = ET.fromstring(PAGE.read_bytes().replace(b"v1</id>", b"v2</id>"))
        daily_papers.gather(lambda start: newer)
        daily_papers.decide({A}, "added")
        self.assertEqual(daily_papers.having("added")[0]["version"], 1)

    def test_arxiv_failure_changes_nothing(self):
        daily_papers.gather(page)
        before = collect.DAILY.read_bytes()
        def down(start):
            raise urllib.error.URLError("down")
        empty = lambda start: ET.fromstring('<feed xmlns="http://www.w3.org/2005/Atom"/>')
        for fetch in (down, empty):
            self.assertEqual(daily_papers.gather(fetch), [])
            self.assertEqual(collect.DAILY.read_bytes(), before)

    def test_the_sentence_that_names_jepa(self):
        self.assertEqual(daily_papers.mention({"title": "T", "abstract": "Robots are hard. We propose Alpha-JEPA. It works."}), "We propose Alpha-JEPA.")
        long = daily_papers.mention({"title": "T", "abstract": "word " * 200 + "JEPA " + "word " * 200})
        self.assertIn("JEPA", long)
        self.assertLessEqual(len(long), 402)

    def github(self, issue):
        sent = []
        def call(method, path, data=None):
            if method == "GET":
                return [issue]
            sent.append((method, path, data))
        return sent, mock.patch.object(latest_issue, "call", call)

    def test_tick_boxes(self):
        daily_papers.gather(page)
        body = latest_issue.papers_body(daily_papers.having("waiting"))
        self.assertEqual(latest_issue.ticked(body), [])
        for bad in ("@someone", "<b>", "http://evil", "https://evil", "www.evil", "[click]("):
            self.assertNotIn(bad, body)
        self.assertEqual(body.count(f"<!-- add:{A} -->"), 1)
        self.assertIn(f"<https://arxiv.org/abs/{A}v1>", body)
        self.assertIn("We propose Alpha-JEPA for planning.", body)
        for mark in (f"add:{A}", f"skip:{B}", f"add:{C}", f"skip:{C}"):
            body = body.replace(f"- [ ] <!-- {mark} -->", f"- [x] <!-- {mark} -->")
        issue = {"number": 7, "title": latest_issue.PAPERS, "user": {"login": "stranger"}, "body": body}
        sent, patch = self.github(issue)
        with patch:
            latest_issue.main("read", "papers")
            self.assertEqual(len(self.ids("waiting")), 4)
            issue["user"]["login"] = latest_issue.BOT
            latest_issue.main("write", "papers")       # unread ticks are not wiped
            self.assertEqual(sent, [])
            latest_issue.main("read", "papers")
            latest_issue.main("write", "papers")
        self.assertEqual((self.ids("added"), self.ids("skipped"), self.ids("waiting")), ([A], [B], [C, D]))
        self.assertIn("added", daily_papers.having("added")[0])
        self.assertEqual(sent[0][:2], ("PATCH", "issues/7"))
        self.assertEqual(sent[0][2]["body"].count("Both boxes were ticked"), 1)

    def test_the_issue_stays_under_the_github_limit(self):
        daily_papers.gather(page)
        one = daily_papers.having("waiting")[0]
        many = [{**one, "id": f"9912.{n:05d}", "abstract": "JEPA " + "word " * 100} for n in range(400)]
        body = latest_issue.papers_body(many)
        self.assertLess(len(body), 65536)
        self.assertIn("more will appear", body)

    def test_workflow_runs_and_saves_the_search(self):
        flow = (ROOT.parent / ".github" / "workflows" / "daily.yml").read_text()
        for part in ("daily_papers.py collect", "latest_issue.py read papers", "latest_issue.py write papers", "git add pilot/catalogue/daily.json"):
            self.assertIn(part, flow)

    def test_labelling_picks_up_added_papers(self):
        daily_papers.gather(page)
        daily_papers.decide({A}, "added")
        collect.uses(5000)
        text = "".join(f.read_text() for f in (collect.WORK / "uses").glob("pack-*.jsonl"))
        self.assertIn(A, text)
        self.assertNotIn(B, text)

    def test_added_papers_reach_the_site_and_counts_agree(self):
        daily_papers.gather(page)
        by_hand = next(p for p in read(collect.ADDED)["papers"] if p["arxiv"])
        box = daily_papers.load()
        box["papers"][1]["submitted"] = "2026-06-15"
        box["papers"].append({**box["papers"][0], "id": by_hand["id"], "title": by_hand["title"]})
        daily_papers.save(box)
        daily_papers.decide({A, B, by_hand["id"]}, "added")
        out = self.dir / "site"
        build_site.build(out)
        soup = lambda n: BeautifulSoup((out / n).read_text(encoding="utf-8"), "html.parser")
        site, methods = soup("papers.html"), soup("methods.html").get_text()
        script = (out / "assets" / "papers.js").read_text(encoding="utf-8")
        rows = json.loads(script[len("window.JEPA="):].rstrip().rstrip(";"))["papers"]
        got = {p["id"]: p for p in rows}
        self.assertNotIn(C, got)
        self.assertEqual((got[A]["g"]["use"], got[A]["modalities"], got[B]["date"]), ("Others", ["Other"], "2026-06-15"))
        self.assertIn('class="tag added">Added ', got[A]["tags"])
        self.assertTrue(got[by_hand["id"]]["added"].endswith("Z"))       # the by-hand record keeps the time
        self.assertEqual(got[by_hand["id"]]["authors"], ", ".join(papers_page.author(a) for a in by_hand["authors"]))
        self.assertTrue(all(p["added"] for p in rows))
        recent = {p["id"] for p in rows if p.get("recent")}
        self.assertLessEqual({A, B, by_hand["id"]}, recent)
        self.assertEqual(len(recent), 3 + sum("added" in p and p["id"] != by_hand["id"] for p in read(collect.ADDED)["papers"]))
        self.assertRegex(site.select_one("#this-week").text, r"^\d+ papers added this week$")
        self.assertEqual(int(site.select_one("#total").text), len(rows))
        self.assertEqual({r.th.text: int(r.td.text) for r in site.select("#numbers tbody tr")}, Counter(p["date"][:7] for p in rows))
        self.assertEqual({m["data-use"]: int(m.span.text) for m in site.select(".mini")}, Counter(p["g"]["use"] for p in rows))
        self.assertIn(f"{len(rows):,} papers about JEPA", methods)
        self.assertIn("2 papers came from the daily arXiv search", methods)
        self.assertIn("Mostly read and labelled by AI", site.footer.text)

    def test_the_tag_lasts_thirty_days(self):
        p = {"arxiv": A, "use": "Others", "modalities": ["Other"], "added": "2027-01-01T10:00:00Z", "recent": True}
        self.assertIn("Added 1 Jan", papers_page.tags(p, today="2027-01-30"))
        self.assertNotIn("Added", papers_page.tags(p, today="2027-01-31"))
        self.assertNotIn("Added", papers_page.tags({**p, "recent": False}, today="2027-01-02"))
