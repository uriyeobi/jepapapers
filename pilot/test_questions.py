import copy
import unittest

from questions import PRODUCER, check_question, item_digest, project, summary_digest

QUOTE = "This exact sentence appears in the paper."


class QuestionTests(unittest.TestCase):
    def setUp(self):
        ids = [f"2601.0000{n}" for n in range(1, 8)]
        self.papers = {p: {"id": p, "version": 1, "title": p, "abstract": "Unrelated abstract."} for p in ids}
        self.texts = lambda record: f"Body text. {QUOTE} More text."
        self.question = {
            "id": "sample", "question": "Does it work?", "short": "Does it work", "why": "It matters.",
            "standing": "Papers disagree.", "settle": "Run one test.",
            "sides": [{"id": "yes", "label": "Yes"}, {"id": "no", "label": "No"}],
            "evidence": [{"paper": p, "side": "yes" if n % 2 else "no", "finding": "A finding.", "setting": "A setting.",
                          "quote": QUOTE, "section": "§1"} for n, p in enumerate(ids)],
        }

    def batch(self, held=(), questions=None):
        """A review batch matching the current digests, with the named records held."""
        records = []
        for q in questions or [self.question]:
            cleared = [i for i in q["evidence"] if f'{q["id"]}/{i["paper"]}' not in held]
            revisions = {f'{q["id"]}/{i["paper"]}': item_digest(q, i, self.papers) for i in q["evidence"]}
            revisions[q["id"]] = summary_digest(q, cleared, self.papers)
            records += [{"id": key, "revision": revision, "verdict": "hold" if key in held else "clear", "reason": "fixture"}
                        for key, revision in revisions.items()]
        return {"reviewer": "test-auditor", "date": "2026-12-25", "records": records}

    def project(self, batch, questions=None):
        return project(questions or [self.question], self.papers, batch, self.texts)

    def test_valid_question_and_uncached_text(self):
        self.assertEqual(check_question(self.question, self.papers, self.texts), [])
        self.assertEqual(len(check_question(self.question, self.papers, lambda record: None)), 7)

    def test_invalid_questions_are_rejected(self):
        def item(**patch):
            return lambda q: q["evidence"][0].update(patch)
        changes = {
            "bad ID": lambda q: q.update(id="Bad ID"),
            "missing why": lambda q: q.update(why=" "),
            "standing has": lambda q: q.update(standing="word " * 86),
            "two to four": lambda q: q.update(sides=q["sides"][:1]),
            "unknown side": item(side="maybe"),
            "listed twice": item(paper="2601.00002"),
            "not an included paper": item(paper="2601.99999"),
            "quote not found": item(quote="This sentence is not in the paper at all."),
            "20 to 420": item(quote="Too short"),
            "missing section": item(section=""),
            "finding has": item(finding="word " * 41),
        }
        for message, change in changes.items():
            q = copy.deepcopy(self.question)
            change(q)
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                check_question(q, self.papers, self.texts)

    def test_held_evidence_is_left_out(self):
        shown, dropped = self.project(self.batch(held={"sample/2601.00001"}))
        self.assertEqual(dropped, {})
        self.assertEqual([i["paper"] for i in shown[0]["evidence"]], sorted(self.papers)[1:])
        self.assertEqual({i["version"] for i in shown[0]["evidence"]}, {1})
        self.assertEqual(shown[0]["reviewed"], "2026-12-25")

    def test_held_summary_keeps_the_problem_without_the_sentence(self):
        other = dict(self.question, id="other")
        shown, dropped = self.project(self.batch({"sample"}, [self.question, other]), [self.question, other])
        self.assertEqual([q["id"] for q in shown], ["sample", "other"])
        self.assertEqual(dropped, {})
        self.assertEqual(shown[0]["answer"], "")
        self.assertNotIn("answer", shown[1])
        shown, dropped = self.project(self.batch({"sample/2601.00001", "sample/2601.00002"}))
        self.assertEqual(shown, [])
        self.assertIn("5 cleared papers", dropped["sample"])

    def test_any_edit_voids_the_review(self):
        batch = self.batch()
        self.assertEqual(len(self.project(batch)[0]), 1)
        edits = [lambda q, f=f: q.update({f: q[f] + " Edited."}) for f in ("why", "standing", "settle", "short")]
        edits += [lambda q, f=f: q["evidence"][0].update({f: "Edited."}) for f in ("finding", "setting", "section")]
        edits += [lambda q: q["evidence"][0].update(side="yes"), lambda q: q["sides"][0].update(label="Edited")]
        for n, edit in enumerate(edits):
            q = copy.deepcopy(self.question)
            edit(q)
            with self.subTest(edit=n), self.assertRaisesRegex(ValueError, "stale"):
                self.project(batch, [q])
        self.papers["2601.00001"]["version"] = 2
        with self.assertRaisesRegex(ValueError, "stale"):
            self.project(batch)

    def test_reviews_must_be_independent_and_complete(self):
        batch = self.batch()
        with self.assertRaisesRegex(ValueError, "independent"):
            self.project(dict(batch, reviewer=PRODUCER))
        with self.assertRaisesRegex(ValueError, "missing review"):
            self.project(dict(batch, records=batch["records"][1:]))
        with self.assertRaisesRegex(ValueError, "unknown review"):
            self.project(dict(batch, records=batch["records"] + [dict(batch["records"][0], id="ghost")]))


if __name__ == "__main__":
    unittest.main()
