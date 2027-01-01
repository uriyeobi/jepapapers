import copy
import unittest
from pathlib import Path

from evidence import PRODUCER, ROOT, check_guide, guide_digest, guide_inputs, load_talks, project_guide, read


class GuideTests(unittest.TestCase):
    def setUp(self):
        self.items, self.papers, self.sources = guide_inputs()
        self.talks = load_talks()
        self.batch = read(ROOT / "guide_reviews.json")

    def reject(self, pattern, change, index=0):
        items = copy.deepcopy(self.items)
        change(items[index])
        with self.assertRaisesRegex(ValueError, pattern):
            check_guide(items, self.papers, self.sources)

    def test_current_guide_is_cleared(self):
        cleared = project_guide(self.items, self.papers, self.sources, self.batch)
        self.assertEqual(len(cleared), len(self.items))
        self.assertFalse(any(i["kind"] == "watch" for i in cleared))

    def test_rejects_unsourced_or_held(self):
        self.reject("unsourced", lambda i: i.update(sources=[]))
        self.reject("held paper", lambda i: i["sources"][0].update(paper="2612.13120"))
        self.reject("missing section", lambda i: i["sources"][0].update(section=" "))
        self.reject("empty statement", lambda i: i.update(text=" "))
        takeaway = next(n for n, i in enumerate(self.items) if i["kind"] == "takeaway")
        self.reject("invalid status", lambda i: i.update(status="proven"), takeaway)
        start = next(n for n, i in enumerate(self.items) if i["kind"] == "start")
        self.reject("incomplete start", lambda i: i.pop("caveat"), start)

    def test_talks_catalogue_loads(self):
        self.assertGreaterEqual(len(self.talks), 50)

    def test_load_talks_rejects_bad_rows(self):
        bad = copy.deepcopy(self.talks)
        bad[0]["id"] = "short"
        bad[0]["youtube_id"] = "short"
        path = ROOT / "talks.json"
        original = path.read_text(encoding="utf-8")
        try:
            path.write_text(__import__("json").dumps(bad), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid YouTube id"):
                load_talks()
        finally:
            path.write_text(original, encoding="utf-8")

    @unittest.skipUnless((ROOT / "fulltext").exists(), "run fulltext.py to check passages")
    def test_rejects_invented_passage(self):
        self.reject("passage not found", lambda i: i["sources"][0].update(quote="JEPA always wins on every task"))

    def test_missing_fulltext_is_reported(self):
        self.assertTrue(check_guide(self.items, self.papers, self.sources, Path("/nonexistent")))

    def test_changed_statement_or_source_is_stale(self):
        items = copy.deepcopy(self.items)
        items[0]["text"] += " Edited."
        with self.assertRaisesRegex(ValueError, "stale"):
            project_guide(items, self.papers, self.sources, self.batch)
        versions = {pid: s["version"] for pid, s in self.sources.items()}
        bumped = dict(versions, **{items[1]["sources"][0]["paper"]: 99})
        self.assertNotEqual(guide_digest(items[1], versions), guide_digest(items[1], bumped))

    def test_review_must_be_independent_and_complete(self):
        with self.assertRaisesRegex(ValueError, "independent"):
            project_guide(self.items, self.papers, self.sources, dict(self.batch, reviewer=PRODUCER))
        with self.assertRaisesRegex(ValueError, "missing guide review"):
            project_guide(self.items, self.papers, self.sources, dict(self.batch, records=self.batch["records"][1:]))

    def test_held_statement_is_not_cleared(self):
        batch = copy.deepcopy(self.batch)
        batch["records"][0]["verdict"] = "hold"
        cleared = project_guide(self.items, self.papers, self.sources, batch)
        self.assertNotIn(self.items[0]["text"], [i["text"] for i in cleared])


if __name__ == "__main__":
    unittest.main()
