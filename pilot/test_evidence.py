import unittest

from evidence import (ROOT, PRODUCER, CARD_VERSIONS, approved, approved_cards, card_revision,
                      digest, project, project_cards, read)


class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.source = read(ROOT / "sources/2301.08243.json")
        self.card = dict(id="2301.08243", added="2026-12-15", name="I-JEPA", role="Core",
                         modalities=["Image"], idea="Predict representations of image regions.",
                         detail="One context block supplies the input.", reason="Introduces I-JEPA",
                         evidence=["from a single context block"], decision="include")
        self.audit = dict(id=self.card["id"], reviewer="test-review", reason="fixture",
                          date="2026-12-24", verdict="clear", revision=digest(self.source, self.card))
        self.note = next(c for c in read(ROOT / "card_notes.json") if c["id"] == "2301.08243")

    def test_no_internal_data(self):
        public = project(self.source, self.card, self.audit)
        self.assertFalse({"reason", "abstract", "reviewer", "decision"} & public.keys())
        self.assertTrue(public["source"].endswith("2301.08243v3"))

    def test_changed_source_or_copy(self):
        with self.assertRaisesRegex(ValueError, "stale"):
            project(dict(self.source, version=4), self.card, self.audit)
        with self.assertRaisesRegex(ValueError, "stale"):
            project(self.source, dict(self.card, detail="Altered."), self.audit)

    def test_incidental_mention_and_incomplete_or_unsupported_copy(self):
        for patch in ({"decision": "hold", "reason": "incidental mention"},
                      {"decision": "exclude"}, {"decision": "false"}, {"idea": ""},
                      {"detail": ""}, {"evidence": ["not present in the original"]},
                      {"idea": "It significantly outperforms all alternatives."}):
            card = dict(self.card, **patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                project(self.source, card, dict(self.audit, revision=digest(self.source, card)))

    def test_independent_audit(self):
        for verdict in ("hold", "exclude"):
            self.assertIsNone(project(self.source, self.card, dict(self.audit, verdict=verdict)))
        for patch in ({"reviewer": PRODUCER}, {"verdict": "false"}, {"verdict": True}):
            with self.assertRaises(ValueError):
                project(self.source, self.card, dict(self.audit, **patch))

    def test_question_cards_need_exact_evidence_and_independent_clearance(self):
        revision = card_revision(self.source, self.note)
        batch = {"reviewer": "card-auditor", "date": "2026-12-25",
                 "records": [{"id": "2301.08243", "revision": revision, "verdict": "clear", "reason": "ok"}]}
        self.assertEqual(project_cards([self.note], {"2301.08243": self.source}, batch)["2301.08243"]["question"],
                         self.note["question"]["text"])
        held = project_cards([self.note], {"2301.08243": self.source},
                             {**batch, "records": [dict(batch["records"][0], verdict="hold")]})
        self.assertEqual(held, {})
        stale = project_cards([self.note], {"2301.08243": self.source},
                              {**batch, "records": [dict(batch["records"][0], revision="0" * 64)]})
        self.assertEqual(stale, {})
        bad = dict(self.note, question=dict(self.note["question"], quote="not in the abstract"))
        with self.assertRaises(ValueError):
            card_revision(self.source, bad)
        self.assertEqual(set(approved_cards(approved())), set(CARD_VERSIONS))
