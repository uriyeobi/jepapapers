import json
import re
import unittest
from collections import Counter
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup
from PIL import Image

import build_site
import collect
import daily_papers
import front_page
import labels
import latest_issue
import layout
import news
import news_page
import theme
from build_site import build
from evidence import ROOT, CARD_VERSIONS, approved, approved_cards, read
from layout import ADDRESS, NAV_PAGES, SITE
from papers_page import COLORS, chart_group_order, modality_label_order, papers_page
from plain_text import clean_quote, detex, only_drops_repeats
from questions import approved_questions


def daily_ids():
    taken = read(ROOT / "catalogue" / "arxiv.json")["records"] + read(ROOT / "catalogue" / "added.json")["papers"]
    return {r["id"] for r in build_site.daily_rows(taken, daily_papers.having("added"))}


def soup(path):
    return BeautifulSoup(path.read_text(encoding="utf-8"), "html.parser")


class SiteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.out = Path(work.name) / "preview"
        cls.out.mkdir()
        (cls.out / "stale.html").touch()
        build(cls.out)
        cls.front, cls.papers_page, cls.methods = (soup(cls.out / f"{n}.html") for n in ("index", "papers", "methods"))
        cls.news = soup(cls.out / "news.html")
        cls.claim = front_page.load()
        cls.cleared = approved_questions()
        cls.reviewed = approved()
        script = (cls.out / "assets" / "papers.js").read_text(encoding="utf-8")
        cls.data = json.loads(script[len("window.JEPA="):].rstrip().rstrip(";"))
        cls.papers = cls.data["papers"]

    def test_export_and_pages_match_the_catalogue(self):
        self.assertFalse((self.out / "stale.html").exists())
        self.assertEqual(read(self.out / "site_papers.json"), {"papers": self.reviewed})
        self.assertEqual(len(self.reviewed), 15)
        ids = [p["id"] for p in self.papers]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue({p["id"] for p in self.reviewed} <= set(ids))
        # Only arXiv papers from the first capture ever had pages of their own.
        self.assertEqual({p.stem for p in (self.out / "paper").glob("*.html")}, set(labels.load("modalities.json")))
        self.assertNotIn("2612.13120", ids)
        self.assertEqual([p["date"] for p in self.papers], sorted((p["date"] for p in self.papers), reverse=True))

    def test_chart_table_and_small_charts_count_the_same_papers(self):
        shown = self.papers
        self.assertIsNone(self.papers_page.select_one("#self"))
        self.assertNotIn("Self-posted", self.papers_page.get_text())
        self.assertIsNone(self.papers_page.select_one("#numbers"))
        self.assertNotIn("Show the numbers as a table", self.papers_page.get_text())
        self.assertEqual(int(self.papers_page.select_one("#total").text), len(shown))
        self.assertEqual(sum(Counter(p["date"][:7] for p in shown).values()), len(shown))
        for key, colors in COLORS.items():
            self.assertTrue({p["g"][key] for p in self.papers} <= set(colors), key)
        self.assertNotIn("Mixed", COLORS["modality"])
        for p in self.papers:
            self.assertIn(p["g"]["modality"], p["modalities"])
        self.assertTrue(self.papers_page.select(".mini"))
        for mini in self.papers_page.select(".mini"):
            count = sum(mini["data-use"] == p["g"]["use"] for p in shown)
            self.assertEqual(int(mini.span.text), count)

    def test_every_colour_comes_from_the_named_set(self):
        allowed = set(theme.PALETTE.values()) | set(theme.EXCEPTIONS.values())
        literal = re.compile(r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b|\b(?:rgba?|hsla?)\(")
        styles = (ROOT / "assets" / "styles.css").read_text(encoding="utf-8")
        rest = re.sub(r"--[\w-]+: #[0-9a-f]{6};", "", styles)
        for name, text in (("styles.css", rest), ("front.css", (ROOT / "assets" / "front.css").read_text(encoding="utf-8"))):
            self.assertEqual(literal.findall(text), [], name)
            self.assertIsNone(re.search(r"(?:color|background|fill|stroke)\s*:\s*(?:white|black|red|blue|gr[ae]y)\b", text), name)
        for name in ("app.js", "front.js", "follow.js"):
            text = (ROOT / "assets" / name).read_text(encoding="utf-8")
            self.assertEqual(re.findall(r"['\"]#[0-9a-fA-F]{3,8}['\"]", text), [], name)
        for name in ("layout.py", "papers_page.py", "front_page.py", "news_page.py", "methods_page.py"):
            self.assertEqual(re.findall(r"#[0-9a-fA-F]{6}\b|\"#fff\"", (ROOT / name).read_text(encoding="utf-8")), [], name)
        for page in (self.front, self.papers_page, self.news, self.methods):
            for item in page.select("[fill], [stroke], [style]"):
                for value in re.findall(r"#[0-9a-fA-F]{3,8}", " ".join(item.get(k, "") for k in ("fill", "stroke", "style"))):
                    self.assertIn(value, allowed)

    def test_named_colours_have_enough_contrast(self):
        c = theme.PALETTE
        for ground in ("paper", "soft"):
            for text in ("ink", "muted", "action", "right", "wrong"):
                self.assertGreaterEqual(theme.contrast(c[text], c[ground]), 4.5, (text, ground))
            for mark in ["edge", *(k for k in c if k.startswith(("use-", "side-")))]:
                self.assertGreaterEqual(theme.contrast(c[mark], c[ground]), 3, (mark, ground))
        for text in ("ink", "muted"):
            self.assertGreaterEqual(theme.contrast(c[text], c["line"]), 4.5, (text, "line"))
        for side in (k for k in c if k.startswith("side-")):       # the + inside each dot on Home
            self.assertGreaterEqual(theme.contrast(c["paper"], c[side]), 4.5, side)

    def test_chart_and_tags_share_one_colour_per_use(self):
        self.assertEqual(len(set(COLORS["use"].values())), len(COLORS["use"]))
        self.assertEqual(COLORS["use"]["Others"], COLORS["modality"]["Other"])
        for group in ("modality", "published"):
            solid = [v for k, v in COLORS[group].items() if k not in ("Action", self.data["diamond"])]
            self.assertEqual(len(set(solid)), len(solid), group)
        for p in self.papers:
            self.assertIn(f'class="tag use" style="--c:{self.data["colors"]["use"][p["g"]["use"]]}"', p["tags"])
        self.assertIn("button.style.setProperty('--c', colors[group][value])", (ROOT / "assets" / "app.js").read_text(encoding="utf-8"))

    def test_every_page_knows_the_newest_time(self):
        stamp = lambda s: s if len(s) > 10 else s + "T00:00:00Z"
        seen = [json.loads(p.select_one("script[data-visit]")["data-visit"]) for p in (self.front, self.news, self.papers_page)]
        self.assertTrue(all(s == seen[0] for s in seen))
        self.assertEqual(seen[0]["papers"], Counter(stamp(p["added"]) for p in self.papers))
        self.assertEqual(seen[0]["news"], Counter(s["data-shown"] for s in self.news.select(".story")))
        self.assertEqual(seen[0]["newest"], max([*seen[0]["papers"], *seen[0]["news"]]))
        self.assertNotIn("sinceLastVisit", (ROOT / "assets" / "app.js").read_text(encoding="utf-8"))
        self.assertNotIn("captured", self.data)
        self.assertNotIn("jepa_last_visit", (ROOT / "assets" / "app.js").read_text(encoding="utf-8"))

    def test_tags_are_boxed_and_in_order(self):
        rank = {name: i for i, name in enumerate(modality_label_order(self.papers))}
        details = labels.load("modalities.json")
        for p in self.papers:
            tags = BeautifulSoup(p["tags"], "html.parser").select(".tag")
            kinds = [t["class"][1] for t in tags]
            before = kinds[:kinds.index("use")]
            self.assertIn(before, (["venue"], ["arxiv"], ["venue", "arxiv"]), p["id"])       # always says where it is
            self.assertEqual("venue" in before, bool(p["venue"]))
            self.assertEqual(set(kinds[len(before) + 1:]) - {"modality"}, set())
            self.assertEqual(tags[kinds.index("use")].text, p["g"]["use"])
            if p["id"][0].isdigit():
                self.assertIn(f"arXiv {p['id']}", [t.text for t in tags])
            after = [t.text for t in tags[kinds.index("use") + 1:]]
            primary = [t for t in after if t != "Action-conditioned"]
            self.assertEqual(primary, sorted(p["modalities"], key=lambda name: (rank.get(name, 99), name)), p["id"])
            self.assertNotIn("Action", after)
            conditioned = any(f["use"] == "condition" and f["form"] == "Action"
                              for f in details.get(p["id"], {}).get("forms", []))
            self.assertEqual("Action-conditioned" in after, conditioned, p["id"])
            if conditioned:
                self.assertEqual(after[-1], "Action-conditioned", p["id"])
            for m in p["modalities"]:
                self.assertIn(m, self.data["colors"]["modality"])
                self.assertNotEqual(m, "Not stated")

    def test_modality_labels_map_to_public_forms(self):
        v2 = labels.load("modalities.json")
        added = {p["id"] for p in read(ROOT / "catalogue" / "added.json")["papers"]}
        added |= daily_ids()
        self.assertEqual(set(v2) | added, {p["id"] for p in self.papers})
        self.assertFalse(set(v2) & added)
        for pid, detail in v2.items():
            forms = detail["forms"]
            self.assertTrue(forms)
            for form in forms:
                self.assertIn(form["form"], labels.MODES)
                self.assertIn(form["use"], labels.USES)
                if detail.get("from_abstract"):
                    continue
                self.assertGreaterEqual(len(form.get("quote") or ""), 10)
            self.assertIn(pid, {p["id"] for p in self.papers})
        by_id = {p["id"]: p for p in self.papers}
        full = read(ROOT / "catalogue" / "fulltext_data.json")
        for pid, detail in v2.items():
            row = by_id[pid]
            settled = full.get(pid, {})
            if settled.get("status") in ("agreed", "settled") and settled.get("data"):
                self.assertEqual(row["modalities"], settled["data"])
            for m in row["modalities"]:
                self.assertIn(m, (*labels.PUBLIC_MODES, "Theory / no data"))
                self.assertNotEqual(m, "Action")
        self.assertTrue(self.papers_page.select("#modality input"))
        self.assertFalse(self.papers_page.select("#source, #idea, #family, #role"))
        values = [box["value"] for box in self.papers_page.select("#modality input")]
        expected = [m for m in modality_label_order(self.papers) if m in COLORS["modality"] and m != "Action"]
        self.assertEqual(values, expected)
        self.assertEqual(values, [m for m in chart_group_order(self.papers) if m != "Action"])
        self.assertIn("Structured", values)
        self.assertNotIn("Action", values)
        self.assertNotIn("Mixed", values)
        for p in self.papers:
            self.assertNotIn("Modality evidence", p["note"])
            self.assertNotIn("Venue source", p["note"])
            self.assertNotIn(" only", p["tags"])

    def test_latex_is_plain_text_on_paper_pages(self):
        by_id = {p["id"]: p for p in self.papers}
        self.assertIn("S²-JEPA", by_id["2612.29447"]["title"])
        self.assertNotIn("$", by_id["2612.29447"]["title"])
        self.assertIn("D-JEPA·T2I", by_id["2411.14808"]["abstract"])
        self.assertNotIn(r"\textbf", by_id["2411.14808"]["abstract"])
        self.assertNotIn("$", by_id["2411.14808"]["abstract"])
        self.assertNotIn(r"\mathrm", by_id["2611.05847"]["note"])
        self.assertNotIn(r"\mathbb", by_id["2611.05847"]["note"])
        self.assertEqual(detex(r"S$^2$-JEPA"), "S²-JEPA")
        self.assertEqual(detex(r"\textbf{D-JEPA$\cdot$T2I}"), "D-JEPA·T2I")

    def test_question_cards_and_abstract_fallback(self):
        cards = approved_cards(self.reviewed)
        self.assertEqual(set(cards), set(CARD_VERSIONS))
        by_id = {p["id"]: p for p in self.papers}
        for pid, card in cards.items():
            row = by_id[pid]
            self.assertTrue(row["card"])
            self.assertEqual(row["question"], card["question"])
            self.assertEqual(row["bullets"], card["bullets"])
            self.assertIn(card["question"], row["note"])
            self.assertIn("Key idea", row["note"])
            self.assertIn("Abstract", row["note"])
            self.assertIn(row["abstract"], BeautifulSoup(row["note"], "html.parser").get_text())
            self.assertNotIn("Longer version", row["note"])
            self.assertNotIn("Evidence from the abstract", row["note"])
            self.assertNotIn("Not yet reviewed", row["note"])
            self.assertNotIn(">Role<", row["note"])
            self.assertNotIn("Data source", row["note"])
        for p in self.papers:
            old = self.out / "paper" / f"{p['id']}.html"
            if old.exists():
                self.assertTrue(soup(old).find("a", href=f"../papers.html?paper={p['id']}"))
            if not p["card"]:
                self.assertFalse(p["question"])
                self.assertIn("Abstract", p["note"])
                self.assertNotIn("Key idea", p["note"])
        facet_ids = {f["id"] for f in self.papers_page.select(".facet")}
        self.assertEqual(facet_ids, {"use", "modality", "published", "year"})
        self.assertIsNotNone(self.papers_page.select_one("#discovery"))
        self.assertEqual([b["data-group"] for b in self.papers_page.select("[data-group]")], ["use", "modality", "published"])

    def test_code_links_are_repository_addresses(self):
        import code_links
        saved = code_links.load()
        hosts = set(code_links.HOSTS)
        shown = 0
        for paper in self.papers:
            link = BeautifulSoup(paper["links"], "html.parser")
            code = [a["href"] for a in link.select("a") if a.get_text() == "Code ↗"]
            if not paper.get("code"):
                self.assertEqual(code, [], paper["id"])
                continue
            shown += 1
            self.assertEqual(code, [paper["code"]], paper["id"])
            tidy = code_links.tidy(paper["code"])
            self.assertEqual(tidy, paper["code"], paper["id"])
            self.assertIn(paper["code"].split("/")[2], hosts)
            self.assertNotIn(paper["id"], saved.get("block", []))
        self.assertGreater(shown, 100)
        self.assertEqual(code_links.tidy("https://github.com/RoboOpus/ACG-WAM.Website"),
                         "https://github.com/RoboOpus/ACG-WAM")
        self.assertEqual(code_links.from_record({"abstract": "Code: https://github.com/a/one and https://github.com/b/two"}), "")
        self.assertIn("https://github.com/vladisai/JEPA_SSL_NeurIPS_2022",
                      next(p["links"] for p in self.papers if p["id"] == "2211.10831"))

    def test_links_between_pages(self):
        ids = {p["id"] for p in self.papers}
        for path in self.out.rglob("*.html"):
            page = soup(path)
            found = [item["id"] for item in page.select("[id]")]
            self.assertEqual(len(found), len(set(found)))
            for tag in page.select("[href], [src]"):
                link = urlsplit(tag.get("href") or tag.get("src"))
                if link.scheme:
                    self.assertEqual(link.scheme, "https")
                    continue
                base = "/" + ADDRESS.split("/", 3)[3]       # the 404 page links from the site root
                local = self.out / link.path[len(base):] if link.path.startswith(base) else path.parent / link.path if link.path else path
                target = local.resolve()
                self.assertTrue(target.is_relative_to(self.out.resolve()) and target.is_file(), target)
                self.assertTrue(set(parse_qs(link.query).get("paper", [])) <= ids)
                if link.fragment:
                    self.assertIn(f'id="{link.fragment}"', target.read_text(encoding="utf-8"))
        nav = [f"{name}.html" for name, _ in NAV_PAGES]
        self.assertEqual(nav, ["index.html", "papers.html", "news.html"])
        self.assertEqual([label for _, label in NAV_PAGES], ["Home", "Papers", "Latest"])
        self.assertEqual(self.news.h1.text, "Latest")
        for page, current in ((self.front, "index.html"), (self.papers_page, "papers.html"), (self.news, "news.html"), (self.methods, None)):
            self.assertEqual([a["href"] for a in page.select("header nav a")], nav)
            self.assertEqual([a["href"] for a in page.select("nav [aria-current]")], [current] if current else [])
            self.assertEqual(page.title.string, SITE)
            self.assertEqual(page.select_one(".brand")["href"], "index.html")
            self.assertTrue(page.select_one(".brand img")["src"].startswith("assets/icon.svg"))
            self.assertTrue(page.select_one("link[rel=icon]")["href"].startswith("assets/icon.svg"))
            self.assertTrue(page.select_one('footer a[href="methods.html"]'))

    def test_feeds_match_the_pages(self):
        from test_feeds import FeedTests, NS, entries, ids, text
        latest, papers = (self.out / "feed.xml").read_bytes(), (self.out / "papers.xml").read_bytes()
        check = FeedTests()
        for data in (latest, papers):
            root = check.valid(data)
            self.assertTrue(all(l.get("href").startswith(ADDRESS) for l in root.findall("a:link", NS)))
        self.assertEqual(Counter((text(e, "title"), e.find("a:link", NS).get("href")) for e in entries(latest)),
                         Counter((a.text, a["href"]) for a in self.news.select(".story .line")))
        recent = sorted((p for p in self.papers if p.get("recent")), key=lambda p: (p["added"], p["date"], p["id"]), reverse=True)[:50]
        self.assertEqual(ids(papers), [p["id"] for p in recent])
        for e, p in zip(entries(papers), recent):
            self.assertEqual(e.find("a:link", NS).get("href"), f'{ADDRESS}papers.html?paper={p["id"]}')
            self.assertEqual(text(e, "title"), p["title"])
        for name in ("index", "papers", "news", "methods", "404"):
            found = [l["href"].rsplit("/", 1)[-1] for l in soup(self.out / f"{name}.html").select('head link[rel=alternate][type="application/atom+xml"]')]
            self.assertEqual(found, ["feed.xml", "papers.xml"], name)
        for page, file in ((self.news, "feed.xml"), (self.papers_page, "papers.xml")):
            self.assertEqual(page.select_one(".title-row .follow > a.btn")["href"], file)
            self.assertTrue(page.select_one("#follow-panel").has_attr("hidden"))

    def test_old_pages_are_gone(self):
        self.assertEqual({p.name for p in self.out.glob("*.xml")}, {"feed.xml", "papers.xml"})
        self.assertEqual({p.name for p in self.out.glob("*.html")}, {"index.html", "playground.html", "papers.html", "news.html", "methods.html", "404.html"})
        for path in [*self.out.glob("*.html"), *self.out.glob("*.xml"), *(p for p in (self.out / "assets").iterdir() if p.suffix != ".png")]:
            text = path.read_text(encoding="utf-8")
            for old in ("explore.html", "guide.html", "questions.html", "landscape.html", "assets/figures"):
                self.assertNotIn(old, text, path.name)

    def test_pages_are_separate_and_search_follows_the_chart(self):
        self.assertEqual([s["id"] for s in self.papers_page.select("main > section")],
                         ["boom", "papers", "open-questions"])
        self.assertIsNotNone(self.papers_page.select_one("#papers > #discovery #q"))
        self.assertEqual([s["id"] for s in self.front.select("main section[id]:not(.lane)")],
                         ["claim", "problems", "guess", *(["week"] if self.front.select_one("#week") else []), "next"])
        # Search still uses the reviewed guide aliases.
        self.assertTrue(any(p["extra"] for p in self.papers))
        # Old homepage links to a paper are sent on, before the page draws.
        self.assertIn('has("paper")) location.replace("papers.html"', self.front.select_one("head script").string)

    def test_playground_is_gone_and_its_old_address_opens_the_front_page(self):
        moved = soup(self.out / "playground.html")
        self.assertEqual(moved.select_one('meta[http-equiv="refresh"]')["content"], "0;url=index.html")
        self.assertFalse(list((self.out / "assets").glob("playground*")))
        for page in (self.front, self.papers_page, self.methods):
            self.assertFalse(page.select('a[href*="playground"]'))
            self.assertNotIn("Playground", page.get_text())

    def test_disagreements_show_only_cleared_questions_and_evidence(self):
        views = {v["id"]: v for v in self.front.select("article.debate")}
        self.assertEqual(sorted(views), sorted(q["id"] for q in self.cleared))
        self.assertTrue(views)
        for q in read(ROOT / "questions.json"):
            if q["id"] not in views:
                self.assertNotIn(q["question"], self.front.get_text())
        # Every view is reachable from the front page.
        self.assertEqual([w["data-pick"] for w in self.front.select("#problems .word")], list(views))
        for q in self.cleared:
            view = views[q["id"]]
            with self.subTest(question=q["id"]):
                answer = view.select_one(".answer")
                if q.get("answer"):
                    self.assertEqual(answer.get_text(), q["answer"])
                else:
                    self.assertIsNone(answer)
                self.assertNotIn("Still open.", view.get_text())
                self.assertIn(q["question"], view.get_text())
                for field in ("why", "standing", "settle"):
                    self.assertNotIn(q[field], view.get_text())
                self.assertNotIn("not a vote", view.get_text())
                self.assertIsNone(view.select_one("details.more"))
                self.assertNotIn("Each dot is a paper", view.get_text())
                self.assertEqual([l["data-side"] for l in view.select(".lane")], [s["id"] for s in q["sides"]])
                self.assertEqual(len(view.select(".ev")), len(q["evidence"]))
                self.assertEqual(len(view.select(".dot")), len(q["evidence"]))
                self.assertTrue(view.select_one(".finding.enhanced .opened").has_attr("hidden"))
                for side, lane in zip(q["sides"], view.select(".lane")):
                    n = sum(i["side"] == side["id"] for i in q["evidence"])
                    button = lane.select_one(".show-all")
                    if n > 1:
                        self.assertEqual(button.get_text(), f"Show all {n} papers")
                        self.assertEqual(button["data-all"], f"Show all {n} papers")
                        self.assertIn("enhanced", button.find_parent(class_="lane-tools")["class"])
                    else:
                        self.assertIsNone(button)
                    self.assertEqual(len(lane.select(".dot")), n)
                    if not n:
                        self.assertIn("Nothing on this side has cleared review yet.", lane.get_text())
                for i in q["evidence"]:
                    row = view.select_one(f'[id="ev-{q["id"]}-{i["paper"]}"]')
                    self.assertEqual(row.find_parent(class_="lane")["data-side"], i["side"])
                    dot = view.select_one(f'.dot[data-show="{row["id"]}"]')
                    self.assertIsNotNone(dot)
                    self.assertEqual(dot["data-finding"], i["finding"])
                    self.assertIsNotNone(row.find("a", href=f"papers.html?paper={i['paper']}"))
                    href, _ = front_page.source_link(i["paper"], i, {p["id"]: p for p in self.papers})
                    self.assertIsNotNone(row.find("a", href=href))
                    self.assertEqual(row.blockquote.text, i.get("shown") or clean_quote(i["quote"]))
                    for field in ("finding", "setting", "section"):
                        self.assertIn(i[field], row.get_text())
                self.assertIsNone(view.select_one('a[href*="issues/new"]'))
        missing = self.front.select('#problems a[href*="issues/new"]')
        self.assertEqual(len(missing), 1)
        link = urlsplit(missing[0]["href"])
        self.assertEqual(link.path, "/uriyeobi/jepaandbeyond/issues/new")
        self.assertIn("missing paper", parse_qs(link.query)["title"][0])
        terms = self.front.select_one("#terms")
        self.assertEqual(terms.find_next_sibling("p").select_one("a")["href"], missing[0]["href"])
        for word in ("Embedding", "Gains shrink", "Add-on", "LLM", "VLM", "VLA"):
            self.assertIn(word, terms.get_text())

    def test_new_questions_join_the_row_and_none_leaves_no_gap(self):
        by_id = {p["id"]: p for p in self.reviewed + self.papers}
        added = dict(self.cleared[0], id="made-up", short="Made-up question")
        page = BeautifulSoup(front_page.page(self.claim, [*self.cleared, added], by_id), "html.parser")
        self.assertIn("made-up", [w["data-pick"] for w in page.select(".word")])
        self.assertIsNotNone(page.select_one("article#made-up"))
        empty = BeautifulSoup(front_page.page(self.claim, [], {}), "html.parser")
        self.assertFalse(empty.select("#problems, .debate"))
        self.assertIsNotNone(empty.select_one("#claim"))

    def test_guess_cards_have_a_source_and_one_correct_answer(self):
        import guesses
        deck = guesses.check()
        self.assertEqual(len(deck), 10)
        self.assertEqual({c["problem"] for c in deck}, set(guesses.PROBLEMS))
        data = json.loads(self.front.select_one("#guess-data").string)
        self.assertEqual([c["id"] for c in data], [c["id"] for c in deck])
        self.assertIn("enhanced", self.front.select_one("#guess")["class"])
        self.assertEqual(self.front.select_one("#guess-title").text, "Guess, then see the paper")
        self.assertNotIn("One real experiment", self.front.get_text())
        self.assertEqual(self.front.h1.get_text(" ").split(), self.claim["headline"].split())
        for card in deck:
            with self.subTest(card=card["id"]):
                self.assertEqual(sum(c["id"] == card["answer"] for c in card["choices"]), 1)
                self.assertTrue(card["paper"])
                self.assertIsNotNone(self.front.select_one(f'a[href="index.html?card={card["id"]}"]'))
                shown = next(c for c in data if c["id"] == card["id"])
                self.assertEqual(shown["answer"], card["answer"])
                self.assertEqual(shown["result"], card["result"])
                self.assertEqual(shown["quote"], card["quote"])
        script = (self.out / "assets" / "front.js").read_text(encoding="utf-8")
        self.assertIn("jepa-guess-seen", script)
        self.assertIn("searchParams.set('card'", script)
        self.assertIn("Math.random()", script)

    def test_a_full_guess_pass_shows_every_card_once(self):
        import random
        import guesses
        deck = guesses.check()
        for seed in range(20):
            order = guesses.full_pass(deck, random.Random(seed))
            self.assertEqual(sorted(order), sorted(c["id"] for c in deck))
        pinned = guesses.draw(deck, [], random.Random(1), pinned="planning-after-epoch")
        self.assertEqual(pinned["id"], "planning-after-epoch")
        self.assertIn("before fine-tuning", pinned["setup"].lower())
        self.assertIn("-0.010", pinned["result"])
        self.assertIn("-0.88", pinned["result"])

    def test_front_page_quotes_the_post_and_stays_short(self):
        c, text = self.claim, lambda el: " ".join(el.get_text(" ").split())
        opening = self.front.select_one("#claim")
        self.assertEqual(self.front.title.string, SITE)
        self.assertNotIn(c["headline"], self.front.title.string)
        self.assertEqual(opening.h1.get_text(" ").split(), c["headline"].split())
        self.assertEqual([p["id"] for p in opening.select(".post")], ["post", "reply"])
        self.assertEqual(opening.select_one("#reply blockquote").text, c["reply"]["text"])
        counts = news.load_views()
        for box, key in (("#post", "post"), ("#reply", "reply")):
            frame = opening.select_one(box)
            self.assertIsNotNone(frame.select_one(f'a[href="{c[key]["url"]}"]'))
            self.assertIn(f'{front_page.short_count(counts[c[key]["id"]]["views"])} Views', text(frame.select_one(".sent")))       # inside the frame
            got = counts[c[key]["id"]]
            for label, field in (("Replies", "replies"), ("Reposts", "reposts"), ("Likes", "likes"), ("Bookmarks", "bookmarks")):
                self.assertIn(front_page.short_count(got[field]), text(frame.select_one(".acts")), label)
            face = frame.select_one("img.face")
            self.assertIsNotNone(face)
            self.assertTrue((self.out / face["src"]).exists())
        for line in c["post"]["lines"]:
            self.assertIn(line, text(opening.blockquote))
        for page in self.out.glob("*.html"):
            self.assertNotIn("twitter.com/widgets", page.read_text(encoding="utf-8"), page.name)
        # The page is about JEPA, not the author of the post, and gives no verdict on him.
        self.assertIsNone(self.front.select_one("#so-far"))
        self.assertIn("have not tested the method behind the claim", self.methods.get_text())
        # Papers may use these words about their own data; the site may not use them about him.
        ours = soup(self.out / "index.html").select_one("#front")
        for papers in ours.select(".lane-papers"):
            papers.decompose()
        for word in ("fraud", "debunk", "fake", "liar", "false"):
            self.assertNotIn(word, text(ours).lower())

    def test_counts_are_cut_the_way_x_cuts_them(self):
        for n, short in ((999, "999"), (1_000, "1K"), (36_364, "36.3K"), (788_340, "788K"), (999_999, "999K"), (12_925_135, "12.9M")):
            self.assertEqual(front_page.short_count(n), short)

    def test_front_page_problems_show_every_reviewed_paper(self):
        cleared = {q["id"]: q for q in self.cleared}
        said = {p["id"]: p for p in self.claim["problems"]}
        # A problem the claim names but no question covers, such as the old Physics one, gets no button.
        order = [pid for pid in said if pid in cleared] + [q for q in cleared if q not in said]
        order.sort(key=lambda pid: -len(cleared[pid]["evidence"]))
        self.assertEqual([w["data-pick"] for w in self.front.select(".word")], order)
        self.assertEqual({q["id"] for q in self.cleared}, {q["id"] for q in read(ROOT / "questions.json")})
        self.assertEqual({q["id"] for q in self.cleared if not q.get("answer")},
                         {"collapse", "reconstruction", "scale", "language"})
        self.assertEqual([w.text for w in self.front.select(".word")],
                         [said.get(pid, cleared[pid]).get("word", cleared[pid]["short"]) for pid in order])
        self.assertFalse(any(w.text.endswith("?") for w in self.front.select(".word")))
        for page in (self.front, self.papers_page, self.methods):
            self.assertFalse(page.select('#physics, [data-pick="physics"], a[href$="#physics"]'))
        for p in self.papers:
            self.assertNotIn("#physics", p["note"])
        for pid in order:
            view, q = self.front.select_one(f"#problems article[id='{pid}']"), cleared[pid]
            answer = view.select_one(".answer")
            if q.get("answer"):
                self.assertEqual(answer.get_text(), q["answer"])
            else:
                self.assertIsNone(answer)
            for side, got in zip(q["sides"], view.select(".lane")):
                self.assertEqual(got.h4.text, side["label"])
                self.assertEqual([d["data-show"] for d in got.select(".dot")],
                                 [f"ev-{q['id']}-{e['paper']}" for e in q["evidence"] if e["side"] == side["id"]])

    def test_changed_front_page_wording_needs_a_new_check(self):
        c = self.claim
        self.assertEqual(c["review"]["revision"], front_page.revision(c))
        self.assertEqual(front_page.revision({**c, "headline": "Another headline"}), front_page.revision(c))
        edited = json.loads(json.dumps(c))
        edited["problems"][0]["answer"] += " Really."
        self.assertNotEqual(front_page.revision(edited), front_page.revision(c))

    def test_disagreements_read_as_a_list_without_javascript(self):
        self.assertFalse(self.front.select("article.debate[hidden], .lane-papers[hidden]"))

    def test_papers_previews_all_questions_as_one_line_links(self):
        section = self.papers_page.select_one("#open-questions")
        ordered = sorted(self.cleared, key=lambda q: -len(q["evidence"]))
        self.assertEqual([a["href"] for a in section.select(".qstrip a")],
                         [f"index.html#{q['id']}" for q in ordered])
        for q, item in zip(ordered, section.select(".qstrip li")):
            self.assertNotIn(q["why"], item.text)
            self.assertIn(f"{len(q['evidence'])} papers", item.text)
        since = self.papers_page.select_one("#papers > #since")
        self.assertTrue(since.find_next_sibling().has_attr("data-visit"))
        self.assertTrue(since.has_attr("hidden"))
        self.assertEqual(since.find_next_sibling().find_next_sibling()["id"], "list")

    def test_paper_cards_link_questions_but_not_citations(self):
        notes = {p["id"]: BeautifulSoup(p["note"], "html.parser") for p in self.papers}
        expected = {pid: [] for pid in notes}
        for q in self.cleared:
            for i in q["evidence"]:
                side = next(s["label"] for s in q["sides"] if s["id"] == i["side"])
                expected[i["paper"]].append((f"index.html#{q['id']}", q["short"], side))
        for pid, note in notes.items():
            found = [(li.a["href"], li.a.text, li.span.text) for li in note.select(".card-questions li")]
            self.assertEqual(found, expected[pid], pid)
        self.assertFalse(any("cites" in p for p in self.papers))
        for text in ((self.out / "assets" / "app.js").read_text(encoding="utf-8"), self.methods.get_text()):
            self.assertNotIn("Citations in this collection", text)
            self.assertNotIn("Cited by", text)

    def test_repeated_formulas_are_shown_once(self):
        for raw, shown in {
            r"(p<0.01p<0.01)": "(p<0.01)", r"r=−0.010r=-0.010.": "r=-0.010.", r"R2=0.00R^{2}=0.00": "R²=0.00",
            r"by 30×30\times,": "by 30×,", r"32%32\% and 4.44.4 pp": "32% and 4.4 pp", r"wcotw_{\text{cot}}": "w_cot",
            "22 million (VM22M) in 2020": "22 million (VM22M) in 2020",
            r"from 17.217.2–18.718.7 to 1.5×1.5\times fewer": "from 17.2–18.7 to 1.5× fewer",
            r"(57.5→77.557.5\rightarrow 77.5)": "(57.5→77.5)", r"0.0025±0.00030.0025\pm 0.0003": "0.0025±0.0003",
            r"p=1.3×10−13p=1.3\times 10^{-13}.": "p=1.3×10⁻¹³.", r"Day→\toNight": "Day→Night",
        }.items():
            self.assertEqual(clean_quote(raw), shown)
        # Whole numbers need a hand-checked version, which may only drop repeats.
        self.assertTrue(only_drops_repeats("43 seconds with JEPA", "4343 seconds with JEPA"))
        for changed in ("44 seconds with JEPA", "43 seconds with MAE", "43 seconds"):
            self.assertFalse(only_drops_repeats(changed, "4343 seconds with JEPA"))
        quotes = {}
        for q in read(ROOT / "questions.json"):
            for i in q["evidence"]:
                quotes.setdefault((q["id"], i["paper"]), []).append(i)
        for key, text in {
            ("collapse", "2608.12939"): "33.3%",
            ("collapse", "2607.03558"): "34.2%",
            ("collapse", "2607.00514"): "λ=0)",
            ("collapse", "2606.01372"): "similarity 1;",
            ("collapse", "2606.01443"): "across 5",
            ("collapse", "2608.07409"): "rank 3,",
            ("collapse", "2610.06805"): "between 1 and 14 out of 384",
            ("collapse", "2608.18746"): "−30× to",
            ("reconstruction", "2607.11064"): "47.6%→59.3%",
            ("reconstruction", "2608.27395"): "43.6%",
            ("reconstruction", "2607.22351"): "1K/5K/10K/63K",
            ("reconstruction", "2612.14476"): "−13.45\xa0dB",
            ("scale", "2606.30068"): "from 16 to 1024",
            ("scale", "2607.27017"): "from 4M to 56M",
            ("scale", "2612.22573"): "85\u200bk panoramas",
            ("language", "2606.20627"): "+44.4%",
            ("language", "2611.30516"): "Pretrained on 15 tasks",
            ("language", "2610.09940"): "72.7%",
            ("language", "2612.04116"): "59.75%",
            ("language", "2612.01242"): "1,059–2,314×",
            ("language", "2612.28897"): "29 evaluations",
            ("language", "2612.14476"): "−13.45\xa0dB",
            ("compute", "2506.16216"): "saves 3 dB",
            ("compute", "2609.13845"): "factor of 2250.",
            ("compute", "2610.26780"): "100 real-video",
            ("compute", "2612.20446"): "1210 parameters",
            ("compute", "2608.28216"): "20 queries",
        }.items():
            item = next(i for i in quotes[key] if text in i.get("shown", ""))
            self.assertIn(text, item["shown"], key)
            self.assertTrue(only_drops_repeats(item["shown"], item["quote"]), key)
            self.assertNotIn("1515", item["shown"])
            self.assertNotIn("33.3%33.3", item["shown"])

    def test_methods_and_noscript(self):
        self.assertIn("How this was made", self.methods.select_one("h1").get_text())
        self.assertIsNotNone(self.methods.select_one(".method-summary"))
        self.assertIn("/uriyeobi/jepaandbeyond/issues/new", self.methods.select_one('a[href*="issues/new"]')["href"])
        noscript = self.papers_page.select_one("noscript").get_text()
        for p in self.papers:
            if len(p["abstract"]) > 300:       # some abstracts start by repeating the title
                self.assertNotIn(p["abstract"][200:280], noscript, p["id"])

    def test_added_papers_say_where_they_were_posted(self):
        by_id = {p["id"]: p for p in self.papers}
        added = read(ROOT / "catalogue" / "added.json")["papers"]
        self.assertFalse({p["id"] for p in added} & set(collect.SAME_WORK))
        waiting = 0
        for p in added:
            row = by_id[p["id"]]
            self.assertEqual(row["g"]["published"], p["where"])
            self.assertEqual(bool(row["venue"]), p["where"] in labels.KINDS)
            full = read(ROOT / "catalogue" / "fulltext_data.json").get(p["id"], {})
            settled = read(ROOT / "catalogue" / "added_modalities.json").get(p["id"], {})
            if full.get("status") in ("agreed", "settled") and full.get("data"):
                self.assertEqual(row["modalities"], full["data"])
            elif settled.get("status") in ("agreed", "settled") and settled.get("data"):
                self.assertEqual(row["modalities"], settled["data"])
            else:
                self.assertEqual(row["modalities"], ["Other"])
                waiting += 1
        self.assertGreater(waiting, 0)
        full, settled = read(ROOT / "catalogue" / "fulltext_data.json"), read(ROOT / "catalogue" / "added_modalities.json")
        ok = lambda row: row.get("status") in ("agreed", "settled") and row.get("data")
        waiting += sum(not ok(full.get(i, {})) and not ok(settled.get(i, {})) for i in daily_ids())
        self.assertIn(f"The other {waiting} have not been labelled yet, so they are counted under Other", self.methods.get_text())
        self.assertNotIn("Not labeled yet", (self.out / "papers.html").read_text(encoding="utf-8"))
        self.assertEqual(len(added), 274)
        self.assertFalse(any(p["where"] == "Self-posted" for p in added))
        self.assertNotIn("Other uses", {p["g"]["use"] for p in self.papers})
        self.assertNotIn("Readers disagreed", {p["g"]["use"] for p in self.papers})
        self.assertIn("Others", COLORS["use"])

    def test_only_approved_news_is_shown(self):
        good = dict(news.item("https://x.com/a/status/12", "2026-12-28", "A post", "private note"), line="A says B.")
        draft = {**good, "id": "draft", "line": "Not approved."}
        good["approved"] = news.digest(good)
        edited = {**good, "id": "edited", "line": "Changed after approval."}
        shown = news.approved_news({"items": [good, draft, edited]})
        self.assertEqual([i["line"] for i in shown], ["A says B."])
        page = BeautifulSoup(news_page.page(shown), "html.parser")
        self.assertEqual(len(page.select(".story")), 1)
        self.assertEqual(page.select_one(".story .mark")["class"], ["mark", "mark-post"])
        self.assertNotIn("private note", page.text)
        self.assertIn("28 Dec 2026", page.text)
        self.assertIn("A says B.", news_page.strip(shown, date(2026, 12, 29)))
        self.assertEqual(news_page.strip(shown, date(2027, 3, 1)), "")
        for change in ({"line": "word " * 26}, {"date": ""}, {"date": "2999-01-01"}, {"url": "http://a.com"}):
            self.assertTrue(news.problems({**good, **change}), change)

    def test_latest_leaves_papers_to_the_papers_page(self):
        paper = dict(news.item("https://arxiv.org/abs/2612.44217", "2026-12-28", "A JEPA paper"), line="A reports B.")
        paper["approved"] = news.digest(paper)
        self.assertEqual(news.approved_news({"items": [paper]}), [])
        box = {"items": []}
        self.assertEqual(news.merge(box, [paper]), [])
        self.assertFalse(self.news.select('.story a[href*="arxiv.org"]') + self.front.select('#week a[href*="arxiv.org"]'))
        stories = self.news.select(".story")
        self.assertTrue(all(s.select_one(".mark svg, img.face, img.icon") for s in stories))       # a quiet month may leave the page empty
        self.assertTrue(all((self.out / img["src"]).exists() for img in self.news.select(".story .shot img, .story img.face, .story img.icon")))
        names = [s.select_one(".who b").text for s in stories]
        self.assertNotIn("huggingface.co", names)
        if any("huggingface.co" in (a.get("href") or "") for a in self.news.select(".story a.line")):
            self.assertIn("Hugging Face", names)
        # An article's photo usually belongs to someone else, so only videos and projects show one.
        for story in stories:
            if story.select_one(".mark-article, .mark-news, .mark-post, img.face"):
                self.assertIsNone(story.select_one(".shot"))

    def test_latest_is_a_rolling_month_with_one_item_per_source(self):
        today = date(2026, 12, 30)
        def made(url, days, line="A says B."):
            i = dict(news.item(url, (today - timedelta(days=days)).isoformat(), "JEPA"), line=line)
            return dict(i, approved=news.digest(i))
        shown = lambda *items: [i["url"] for i in news.latest({"items": list(items)}, today)]
        self.assertEqual(shown(made("https://a.com/old", 31), made("https://b.com/edge", 30), made("https://c.com/new", 1)), ["https://c.com/new", "https://b.com/edge"])
        self.assertEqual(shown(made("https://a.com/1", 5), made("https://www.a.com/2", 2)), ["https://www.a.com/2"])
        self.assertEqual(shown(made("https://lab.github.io/x/", 5), made("https://github.com/Lab/x", 2), made("https://github.com/other/y", 3)),
                         ["https://github.com/Lab/x", "https://github.com/other/y"])
        many = [made(f"https://www.youtube.com/watch?v={n:011d}", n % 20) for n in range(40)]
        self.assertEqual(len(shown(*many)), 40)       # several videos may share a channel; the month is the only limit
        self.assertIn(shown(*many)[0][-2:], ("00", "20"))       # the two from today lead

    def test_ticked_boxes_are_the_only_approvals(self):
        waiting = dict(news.item("https://a.com/1", date.today().isoformat(), "JEPA [x](http://evil) @someone <!-- fake -->"))
        text = latest_issue.body([waiting], [])
        self.assertEqual(latest_issue.ticked(text), [])
        self.assertNotIn("@someone", text)
        self.assertNotIn("<!-- fake", text)
        self.assertEqual(latest_issue.ticked(text.replace("- [ ]", "- [x]")), [waiting["id"]])

    def test_public_pages_can_be_found_and_shared(self):
        for page in (self.front, self.papers_page, self.news, self.methods):
            self.assertIsNone(page.select_one("meta[name=robots]"))
            self.assertNotIn("Private preview", page.get_text())
            self.assertEqual(page.select_one("meta[property='og:type']")["content"], "website")
            self.assertTrue(page.select_one("meta[property='og:image']")["content"].startswith(ADDRESS))
            self.assertEqual(page.select_one("meta[property='og:image:width']")["content"], "1200")
            self.assertEqual(page.select_one("meta[property='og:image:height']")["content"], "630")
            self.assertTrue(page.select_one("meta[name='twitter:image']")["content"].startswith(ADDRESS))
        self.assertIsNotNone(soup(self.out / "404.html").select_one("meta[name=robots]"))
        share = self.out / "assets" / "share.png"
        self.assertTrue(share.exists())
        with Image.open(share) as picture:
            self.assertEqual(picture.size, (1200, 630))
        icon = (self.out / "assets" / "icon.svg").read_text(encoding="utf-8")
        self.assertNotIn("👀", icon)
        self.assertIn("<rect", icon)
        lost = soup(self.out / "404.html")
        self.assertEqual(lost.title.string, SITE)
        self.assertIn("assets/icon.svg", lost.select_one(".brand img")["src"])
        self.assertIn("assets/icon.svg", lost.select_one("link[rel=icon]")["href"])

    def test_latest_leaves_out_introductions(self):
        for title in ("JEPA explained in 10 minutes", "What is JEPA?", "JEPA: The Complete Guide", "Intro to JEPA"):
            self.assertTrue(news.INTRO.search(title), title)
        for title in ("AI 101: The State of JEPA", "Is JEPA open source?", "I Tested V-JEPA 2 on a Home GPU", "Why Everyone Suddenly Cares About JEPA"):
            self.assertFalse(news.INTRO.search(title), title)

    def test_latest_leaves_out_medium_and_keeps_english_youtube(self):
        post = dict(news.item("https://medium.com/@a/jepa-abc", "2026-12-28", "A JEPA post"), line="A writes B.")
        post["approved"] = news.digest(post)
        self.assertEqual(news.approved_news({"items": [post]}), [])
        self.assertEqual(news.merge({"items": []}, [post]), [])
        english = {"videoDetails": {"shortDescription": "A talk about JEPA."},
                   "captions": {"playerCaptionsTracklistRenderer": {"captionTracks": [{"languageCode": "en", "kind": "asr"}]}}}
        dubbed = {"streamingData": {"adaptiveFormats": [{"audioTrack": {"id": "zh.1", "displayName": "Chinese original", "audioIsDefault": True}}]}}
        spoken = {"captions": {"playerCaptionsTracklistRenderer": {"captionTracks": [
            {"languageCode": "zh"}, {"languageCode": "en"}]}}}
        self.assertTrue(news.english_video("JEPA explained", english))
        self.assertFalse(news.english_video("JEPA 讲解", english))
        french = {"videoDetails": {"shortDescription": "Une plongée sous le capot de JEPA et le bilan réel des promesses de la recherche"}}
        self.assertFalse(news.english_video("What JEPA is worth", french))       # YouTube translates titles
        self.assertFalse(news.english_video("JEPA explained", dubbed))
        self.assertFalse(news.english_video("JEPA explained", spoken))

    def test_latest_needs_a_thousand_views_on_youtube_and_x(self):
        self.assertEqual(news.views_of("Video by A. 1,044 views. Hello"), 1044)
        self.assertEqual(news.views_of("35 views"), 35)
        self.assertEqual(news.views_of("no count"), 0)
        quiet = dict(news.item("https://www.youtube.com/watch?v=abcdefghijk", date.today().isoformat(), "A JEPA talk", "12 views"), line="A says B.")
        loud = dict(news.item("https://www.youtube.com/watch?v=lmnopqrstuv", date.today().isoformat(), "A JEPA talk", "1,000 views"), line="A says B.")
        post = dict(news.item("https://x.com/a/status/99", date.today().isoformat(), "A post", "999 views"), line="A says B.")
        self.assertFalse(news.enough_views(quiet))
        self.assertTrue(news.enough_views(loud))
        self.assertFalse(news.enough_views(post))
        waiting = news.candidates({"items": [quiet, loud, post]})
        self.assertEqual([i["id"] for i in waiting], [loud["id"]])

    def test_feeds_keep_only_recent_items_about_jepa(self):
        entry = "<item><title>{}</title><link>https://a.com/{}</link><description>x</description><pubDate>{} 10:00:00 GMT</pubDate></item>"
        rss = "<rss><channel>" + entry.format("JEPA now", 1, "Mon, 28 Dec 2026") + entry.format("JEPA then", 2, "Tue, 01 Dec 2026") \
            + entry.format("Japan", 3, "Mon, 28 Dec 2026") + "</channel></rss>"
        self.assertEqual([f[:3] for f in news.feed(rss, "2026-12-16")], [("https://a.com/1", "2026-12-28", "JEPA now")])

    def test_news_search_ignores_lookalikes(self):
        self.assertTrue(news.WORD.search("Is JEPA solved?"))
        self.assertFalse(news.WORD.search("Tokyo, Japan"))

    def test_empty_states(self):
        self.assertIn("No papers have cleared screening", papers_page([], {}))


class LabelTests(unittest.TestCase):
    def test_labels_follow_from_the_saved_readings(self):
        readings = labels.load("readings.json")["readings"]
        self.assertEqual({p: labels.settle(r) for p, r in readings.items()}, labels.load("labels.json"))
        records = {r["id"]: r for r in labels.load("arxiv.json")["records"]}
        self.assertEqual(set(readings), set(records))
        for pid, reads in readings.items():
            text = " ".join((records[pid]["title"] + " " + records[pid]["abstract"]).split())
            for read_ in reads:
                self.assertIn(" ".join((read_["quote"] or "").split()), text)

    def test_unsettled_inclusion_is_held(self):
        read_ = dict(role="Extension", idea="Theory", family="I-JEPA", modalities=["Image"])
        votes = [dict(read_, decision=d) for d in ("include", "exclude", "hold")]
        self.assertEqual(labels.settle(votes)["decision"], "hold")
        self.assertEqual(labels.settle(votes[:2])["decision"], "hold")

    def test_every_venue_has_a_statement_from_its_source(self):
        records = {r["id"]: r for r in labels.load("arxiv.json")["records"]}
        crossref = labels.load("crossref.json")
        for pid, venue in labels.load("venues.json").items():
            with self.subTest(pid=pid):
                self.assertTrue(labels.venue_ok(venue))
                record = records[pid]
                source = f"{record['journal']} {record['comment']}"
                if venue["source"] == "Crossref":
                    source = f"{crossref[pid]['container']} ({crossref[pid]['year']})"
                self.assertIn(venue["statement"], " ".join(source.split()))

    def test_pending_and_repository_venues_are_rejected(self):
        good = {"label": "NeurIPS 2026", "kind": "Conference", "statement": "Accepted at NeurIPS 2026"}
        self.assertTrue(labels.venue_ok(good))
        for change in ({"statement": "Submitted to IEEE ICRA 2027"}, {"statement": "Under review at ICLR 2027"}, {"statement": ""},
                       {"statement": "Zenodo (2026)"}, {"label": "SSRN"}, {"kind": "Repository"}):
            self.assertFalse(labels.venue_ok({**good, **change}), change)


class VisitTests(unittest.TestCase):
    def setUp(self):
        self.item = dict(news.item("https://a.com/1", date.today().isoformat(), "A JEPA story"), line="A says B.")
        self.box = {"items": [self.item]}
        for patch in (mock.patch.object(news, "load", lambda: self.box), mock.patch.object(news, "save", lambda box: None), mock.patch("builtins.print")):
            patch.start()
            self.addCleanup(patch.stop)

    def test_approval_records_the_first_time_shown(self):
        for approve in (news.approve, latest_issue.approve):
            self.item.update(approved=False)
            self.item.pop("shown", None)
            before = news.digest(self.item)
            approve([self.item["id"]])
            self.assertRegex(self.item["shown"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
            self.assertEqual(news.digest(self.item), before)
            self.item.update(shown="2026-12-31T01:00:00Z", line="A says C.")
            approve([self.item["id"]])
            self.assertEqual(self.item["shown"], "2026-12-31T01:00:00Z")
            self.assertEqual(self.item["approved"], news.digest(self.item))

    def test_pages_carry_the_newest_times(self):
        script = BeautifulSoup(layout.visit_script(["2027-01-02T00:00:00Z"], ["2026-12-24", "2027-01-03T05:00:00Z"]), "html.parser").script
        got = json.loads(script["data-visit"])
        self.assertEqual(got["newest"], "2027-01-03T05:00:00Z")
        self.assertEqual(got["papers"], {"2026-12-24T00:00:00Z": 1, "2027-01-03T05:00:00Z": 1})
        page = news_page.page([{**self.item, "shown": "2027-01-02T00:00:00Z"}])
        self.assertIn('data-shown="2027-01-02T00:00:00Z"', page)


if __name__ == "__main__":
    unittest.main()
