import copy
import random
import unittest

import collect
import results
from results import check_record, printed, side

TEXT = ("On ImageNet our JEPA reaches 81.681.6 top-1 accuracy while MAE reaches 79.3 with the same data. "
        "Accuracy was 70.1, 75.2 and 76.0 for 22M, 86M and 307M parameters. 1,024 tokens. Improvement is clear and holds.")
COMPARE = dict(topic="pixels", main=True, setup="JEPA and MAE on ImageNet with the same data.", finding="JEPA beat MAE.", setting="ImageNet", quote="our JEPA reaches 81.681.6 top-1 accuracy while MAE reaches 79.3",
               where="§4, Table 1", measure="top-1 accuracy (%)", higher_is_better=True, own_method=True, jepa="81.6", other="79.3",
               other_name="MAE", other_kind="reconstruction", wins=1, ties=0, total=1, same_test="yes", same_training="yes", add_on=False)
SERIES = dict(topic="scale", main=True, setup="The same JEPA at three encoder sizes on ImageNet.", finding="Accuracy rose.", setting="ImageNet", quote="Accuracy was 70.1, 75.2 and 76.0 for 22M, 86M and 307M parameters.",
              where="§4", measure="top-1 accuracy (%)", higher_is_better=True, own_method=True, varied="million parameters",
              levels=[{"at": "22", "score": "70.1"}, {"at": "86", "score": "75.2"}, {"at": "307", "score": "76.0"}])


def series(*scores, topic="scale", at=None, higher=True):
    levels = [{"at": str(a), "score": str(s)} for a, s in zip(at or [2 ** i for i in range(len(scores))], scores)]
    return dict(SERIES, topic=topic, levels=levels, higher_is_better=higher)


class CheckTests(unittest.TestCase):
    def test_good_records_pass(self):
        check_record(COMPARE, TEXT)
        check_record(SERIES, TEXT)

    def test_invented_numbers_and_quotes_are_refused(self):
        for change in ({"jepa": "82.6"}, {"other": "9.3"}, {"quote": "our JEPA easily beats every other method"}, {"other_kind": "LLM"},
                       {"wins": 2}, {"wins": 1, "ties": 1}, {"same_test": "maybe"}, {"jepa": None}, {"jepa": None, "other": None}, {"topic": "less-compute"}, {"finding": "word " * 36}, {"higher_is_better": "yes"}, {"topic": "best"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_record({**COMPARE, **change}, TEXT)

    def test_numbers_match_whole_numbers_only(self):
        for value, found in (("81.6", True), ("79.3", True), ("9.3", False), ("79", False), ("22", True), ("1,024", True), ("ViT-L", False)):
            self.assertEqual(printed(value, results.flat(TEXT)), found, value)

    def test_levels_must_be_in_order(self):
        with self.assertRaises(ValueError):
            check_record({**SERIES, "levels": SERIES["levels"][::-1]}, TEXT)


class SideTests(unittest.TestCase):
    def test_comparisons(self):
        for change, want in (({}, "ahead"), ({"higher_is_better": False}, "behind"), ({"other": "81.2"}, "mixed"), ({"same_test": "unclear"}, "unclear"),
                             ({"same_training": "no"}, "unclear"), ({"topic": "language-models", "same_training": "no"}, "ahead"), ({"wins": 0, "ties": 1}, "mixed"),
                             ({"wins": 3, "total": 4}, "ahead"), ({"wins": 1, "total": 4}, "behind"), ({"wins": 2, "total": 4}, "mixed"),
                             ({"wins": 0, "ties": 3, "total": 4, "jepa": None, "other": None}, "mixed")):
            self.assertEqual(side({**COMPARE, **change}), want, change)

    def test_cheaper_only_counts_when_the_results_hold_up(self):
        cost = {**COMPARE, "topic": "less-compute", "higher_is_better": False, "jepa": "79.3", "other": "81.6"}
        for quality, want in (("similar", "ahead"), ("worse", "mixed"), ("unknown", "unclear")):
            self.assertEqual(side({**cost, "quality": quality}), want)
        self.assertEqual(side({**cost, "jepa": "81.6", "other": "79.3", "quality": "worse"}), "behind")

    def test_scale_needs_three_sizes_and_a_smaller_last_gain(self):
        self.assertEqual(side(series(70, 75)), "unclear")
        self.assertEqual(side(series(70, 75, 80)), "helps")
        self.assertEqual(side(series(70, 75, 76)), "shrinks")
        self.assertEqual(side(series(70, 75, 75)), "stops")
        self.assertEqual(side(series(70, 78, 74, 77)), "stops")      # rose at the end, but never passed its best
        self.assertEqual(side(series(5.0, 3.0, 1.0, higher=False)), "helps")
        # The same gain over a much larger jump in size is a smaller gain.
        self.assertEqual(side(series(70, 75, 80, at=[1, 2, 64])), "shrinks")
        self.assertEqual(side(SERIES), "shrinks")
        # 2610.10571 was filed by hand under smaller gains: +0.060, then +0.023. The last jump in size was also
        # half as large, so per doubling the gain barely changed.
        self.assertEqual(side(series(.584, .601, .661, .684, at=[18, 48, 194, 396])), "helps")
        # 2612.06223 was filed by hand under "keeps helping", but most of its gain came from the first two steps.
        self.assertEqual(side(series(69.35, 74.41, 75.87, 76.03, 76.24, at=[21.6, 85.6, 303.1, 630.7, 1011.1])), "shrinks")

    def test_long_plans(self):
        lp = lambda *s, **kw: {**series(*s, topic="long-plans", **kw), "horizon_kind": "lookahead"}
        self.assertEqual(side(lp(90, 60)), "drifts")
        self.assertEqual(side(lp(90, 88)), "holds")
        self.assertEqual(side(lp(.1, .4, higher=False)), "drifts")

    def test_v4_setup_and_two_experiments(self):
        check_record(COMPARE, TEXT)
        papers = {"x": {"abstract": TEXT}}
        reading = {"paper": "x", "data": ["Image"], "results": [COMPARE, {**COMPARE, "main": False}], "skipped": "none"}
        self.assertEqual(results.check_reading(reading, papers, texts=lambda p: TEXT), [])
        bad = {"paper": "x", "data": ["Image"], "results": [COMPARE, COMPARE], "skipped": "none"}
        self.assertTrue(any("exactly one main" in b for b in results.check_reading(bad, papers, texts=lambda p: TEXT)))
        with self.assertRaises(ValueError):
            check_record({**COMPARE, "setup": ""}, TEXT)

    def test_v3_additions(self):
        text = TEXT + " Adds 6.8% overhead. Significance p = 0.001."
        rel = {**COMPARE, "topic": "less-compute", "higher_is_better": False, "jepa": None, "other": None,
               "relative_pct": "6.8", "relative_dir": "slower_or_more", "quality": "similar",
               "quote": "Adds 6.8% overhead. Significance p = 0.001.", "quote2": "our JEPA reaches 81.681.6 top-1 accuracy while MAE reaches 79.3"}
        check_record(rel, text)
        self.assertEqual(side(rel), "behind")
        self.assertEqual(side({**rel, "relative_dir": "faster_or_less"}), "ahead")
        phys_p = dict(topic="physics", main=True, setup="Teleportation versus colour change on Push-T.", finding="Surprised by teleportation.", setting="PushT",
                      quote="Adds 6.8% overhead. Significance p = 0.001.", where="§4", measure="p-value",
                      higher_is_better=False, own_method=True, score=None, p_value="0.001", p_direction="above")
        check_record(phys_p, text)
        self.assertEqual(side(phys_p), "above")

    def test_physics_planning_and_collapse(self):
        physics = dict(topic="physics", higher_is_better=True, score="90", chance="50", control=None)
        for change, want in (({}, "above"), ({"score": "54"}, "near"), ({"control": "91"}, "control"), ({"chance": None}, "unclear")):
            self.assertEqual(side({**physics, **change}), want)
        pairs = lambda *success: [{"prediction": str(i), "success": str(s)} for i, s in enumerate(success, 1)]
        plan = dict(topic="prediction-planning", higher_is_better=True, prediction_is="error", pairs=pairs(80, 60, 40))
        self.assertEqual(side(plan), "yes")
        self.assertEqual(side({**plan, "prediction_is": "quality"}), "no")
        self.assertEqual(side({**plan, "pairs": pairs(80, 40, 60)}), "mixed")
        self.assertEqual(side({**plan, "pairs": pairs(50, 80, 60)}), "no")
        for c, want in (("-0.8", "yes"), ("-0.3", "mixed"), ("0.1", "no")):
            self.assertEqual(side({**plan, "correlation": c}), want)
        self.assertEqual(side({**plan, "prediction_is": "quality", "correlation": "0.8"}), "yes")
        for without, with_, want in (("collapsed", "fine", "mattered"), ("fine", "fine", "unneeded"), ("collapsed", "partly", "not-enough")):
            self.assertEqual(side({"topic": "collapse", "higher_is_better": True, "without": without, "with": with_}), want)

    def test_every_side_has_a_label(self):
        for topic, (_, _, labels) in results.TOPICS.items():
            self.assertTrue(all(labels.values()), topic)


class PlantedMistakeTests(unittest.TestCase):
    def test_a_planted_mistake_changes_the_record_and_still_passes_the_code_check(self):
        ways = set()
        for seed in range(40):
            for r in (COMPARE, SERIES):
                before = copy.deepcopy(r)
                bad, way = results.spoil(r, TEXT, random.Random(seed))
                self.assertEqual(r, before)
                self.assertNotEqual(results.facts(bad), results.facts(r))
                check_record(bad, TEXT)
                ways.add(way)
        self.assertTrue({"swap", "flip", "reverse"} <= ways)


class CollectTests(unittest.TestCase):
    def test_one_paper_in_three_indexes_is_merged(self):
        rows = [collect.row("OpenAlex", "Hydro-JEPA: a world model for rivers", doi="https://doi.org/10.1/AB", when="2026-06-18"),
                collect.row("Semantic Scholar", "Hydro-JEPA: A World Model for Rivers", "We train a JEPA.", arxiv="2606.00001", when="2026-06-20"),
                collect.row("arXiv", "Hydro-JEPA: A World Model for Rivers", "We train a JEPA on rivers.", ["A"], "2026-06-19", "2606.00001"),
                collect.row("OpenAlex", "Another paper about something else", doi="10.1/cd")]
        merged = collect.merge_rows(rows)
        self.assertEqual(sorted(p["id"] for p in merged), ["2606.00001", "doi-10-1-cd"])
        paper = next(p for p in merged if p["arxiv"])
        self.assertEqual((paper["doi"], paper["date"], paper["abstract"]), ("10.1/ab", "2026-06-18", "We train a JEPA on rivers."))
        self.assertEqual(paper["found_in"], ["arXiv", "Semantic Scholar", "OpenAlex"])

    def test_screening_disagreements_are_held(self):
        r = lambda d: {"decision": d}
        self.assertEqual(collect.settle_screening([r("include"), r("include")]), "include")
        self.assertEqual(collect.settle_screening([r("include"), r("exclude")]), "hold")
        self.assertEqual(collect.settle_screening([r("include")]), "hold")


if __name__ == "__main__":
    unittest.main()
