import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import design
from evidence import squash
from labels import load


# The paper texts are not published, so these run only where fulltext.py has cached them.
TEXTS = unittest.skipUnless((design.HERE.parent / "fulltext").exists(), "run fulltext.py to check quotes")


class DesignTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = design.load_design()
        cls.sample = design.select_sample()
        cls.readings = load("design_readings.json")["readings"]

    def test_sample_is_the_labelled_set(self):
        self.assertEqual(len(self.sample), 20)
        self.assertEqual(len(set(self.sample)), 20)
        self.assertEqual(self.data["sample"], self.sample)
        self.assertEqual(set(self.data["papers"]), set(self.sample))

    @TEXTS
    def test_every_reading_quote_matches_its_source(self):
        self.assertEqual(design.check_readings(self.readings), [])

    @TEXTS
    def test_settled_labels_follow_the_readings(self):
        settled = {pid: design.settle_one(pid, self.readings[pid]) for pid in self.sample}
        self.assertEqual(settled, self.data["papers"])

    def test_agreement_is_recomputed_with_kappa(self):
        self.assertEqual(self.data["agreement"], design.agreement(self.readings, self.sample))
        self.assertEqual(self.data["agreement"]["scope_exact"], 1.0)
        for score in self.data["agreement"]["parts"].values():
            self.assertIn("kappa", score)
            self.assertIn("per_value", score)

    @unittest.expectedFailure       # Known miss, accepted by the owner on 30 Dec 2026: "evaluated_on" reached 81%. Methods says so, and no page shows these labels.
    def test_every_part_reaches_the_agreement_target(self):
        for part, score in self.data["agreement"]["parts"].items():
            self.assertGreaterEqual(score["exact"], 0.85, part)

    @TEXTS
    def test_settled_quotes_match_sources(self):
        for pid, entry in self.data["papers"].items():
            hay = design._haystack(pid)
            for d in entry["designs"]:
                for part in design.PARTS:
                    quote = d["parts"][part].get("quote") or ""
                    if quote:
                        self.assertIn(squash(quote), hay, f"{d['id']}/{part}")

    def test_paper_list_comes_from_a_file(self):
        self.assertTrue((design.HERE / "design_ids.txt").exists())
        self.assertFalse([pid for pid in self.sample if "#" in pid or not pid])

    def test_reader_input_matches_words_and_skips_contents_and_references(self):
        filler = "Plain sentence about nothing in particular. " * 60
        text = ("Contents\n1 Introduction\n2 Method\nReferences\nA Extra Details\nAbstract\nReal abstract.\n"
                "1 Introduction\nSemantic features remain useful. " + filler +
                "\n2 Method\n" + filler * 3 + "We update the target encoder as an EMA of the context encoder. " + filler +
                "\nReferences\nA. Bardes, J. Ponce, Y. LeCun. VICReg.\nB. Other. Momentum encoder paper.\nA Extra Details\nAppendix text.")
        body = design.body_text(text)
        self.assertNotIn("Contents", body)
        self.assertNotIn("Bardes", body)
        self.assertIn("Appendix text.", body)
        found = design._windows(body, design._sections(body), design.EVIDENCE["target_encoder"])
        self.assertTrue(found)
        self.assertTrue(all("EMA of the context encoder" in passage for _, passage in found))

    def test_reader_input_holds_the_lejepa_prediction_loss(self):
        text = design.M.text_for("2511.08544", 3)
        if text is None:
            self.skipTest("full text not cached")
        self.assertIn(squash("having all views predict"), squash(design.design_pack(design.records()["2511.08544"], text)))

    def _reading(self, *designs):
        def made(name, prediction):
            values = {"prediction": [prediction], "condition": ["None"], "target_encoder": ["Same encoder"],
                      "gradient_to_target": ["Flows through"], "anti_collapse": ["SIGReg"], "evaluated_on": ["Forecasting"]}
            return {"name": name, "parts": {k: {"values": v, "quote": f"{name} {k}", "section": "Method", "basis": "explicit"} for k, v in values.items()}}
        return {"scope": "Own model", "designs": [made(*d) for d in designs]}

    def test_designs_are_matched_by_name_not_position(self):
        one = self._reading(("Video pretraining", "Masked region"), ("Action predictor", "Future state"))
        two = self._reading(("Action-conditioned predictor", "Future state"), ("Video pretraining stage", "Masked region"))
        settled = design.settle_one(self.sample[0], [one, two])
        self.assertEqual([d["parts"]["prediction"]["values"] for d in settled["designs"]], [["Masked region"], ["Future state"]])
        self.assertFalse(settled["uncertain"])
        self.assertEqual(design.agreement({"x": [one, two]}, ["x"])["parts"]["prediction"]["exact"], 1.0)

    def test_unsettled_labels_stay_visible(self):
        settled = design.settle_one(self.sample[0], [self._reading(("Model", "Masked region")), self._reading(("Model", "Future state"))])
        part = settled["designs"][0]["parts"]["prediction"]
        self.assertEqual((part["values"], part["unsure"], part["quote"]), ([design.DISAGREED], True, ""))

    def test_conflicting_labels_are_rejected(self):
        reading = self._reading(("Model", "Masked region"))
        reading["designs"][0]["parts"]["target_encoder"]["values"] = ["Frozen pretrained"]
        reading["designs"][0]["parts"]["anti_collapse"]["values"] = [design.ARCHITECTURE_ONLY, "SIGReg"]
        problems = " ".join(b[1] for b in design.check_readings({self.sample[0]: [reading]}))
        self.assertIn("frozen target and gradient do not match", problems)
        self.assertIn("mixes an only-value", problems)

    def test_multidesign_isolation_for_vjepa2(self):
        vj2 = self.data["papers"]["2506.09985"]
        self.assertEqual(len(vj2["designs"]), 2)
        # No single design of V-JEPA 2 combines Masked region (#1) with Action (#2).
        for d in vj2["designs"]:
            has_masked = "Masked region" in d["parts"]["prediction"]["values"]
            has_action = "Action" in d["parts"]["condition"]["values"]
            self.assertFalse(has_masked and has_action, d["id"])


if __name__ == "__main__":
    unittest.main()
