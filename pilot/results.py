"""Measured results from JEPA papers: checked against the text, then sorted by written rules (RESULTS.md).

  python3 -B pilot/results.py trial                 choose the 40 trial papers and split them into packs
  python3 -B pilot/results.py check FILE            check one reader's file
  python3 -B pilot/results.py compare               how often the two readers agreed
  python3 -B pilot/results.py sheet                 write the auditor's sheets, with planted mistakes mixed in
  python3 -B pilot/results.py disputes              write the disagreements for the auditor to settle
  python3 -B pilot/results.py score                 how many planted mistakes the auditor caught
  python3 -B pilot/results.py settle                write results.jsonl from agreed and settled records

Readers record facts. Only `side()` decides where a result goes.
"""
import copy
import json
import math
import random
import re
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from evidence import ROOT, read, require, squash
from evidence import FULLTEXT
from labels import PUBLIC_MODES
from questions import PAGE, records, text_of

RUBRIC = "jepa-results/4"
WORK = ROOT / "catalogue" / "work" / "results"
OUT = ROOT / "results.jsonl"
READERS = ("a", "b")
DATA = (*(m for m in PUBLIC_MODES if m != "Not stated"), "Theory / no data")
KINDS = ("reconstruction", "contrastive", "supervised", "LLM", "VLM", "VLA", "other")
AHEAD = {"ahead": "JEPA did better", "behind": "The other method did better", "mixed": "Split, or too close to call"}
# Topic -> (shape, kinds of competitor allowed, {side: plain label})
TOPICS = {
    "pixels": ("compare", ("reconstruction",), {**AHEAD, "behind": "Rebuilding the input did better"}),
    "language-models": ("compare", ("LLM", "VLM", "VLA"), {**AHEAD, "behind": "The language model did better"}),
    "supervised": ("compare", ("supervised",), {**AHEAD, "behind": "Supervised learning did better"}),
    "less-data": ("compare", KINDS, AHEAD),
    "less-compute": ("compare", KINDS, {**AHEAD, "ahead": "JEPA cost less", "behind": "JEPA cost more"}),
    "scale": ("series", (), {"helps": "Bigger kept helping", "shrinks": "Gains got smaller", "stops": "Gains stopped or reversed"}),
    "long-plans": ("series", (), {"holds": "Held up over longer plans", "drifts": "Got worse over longer plans"}),
    "physics": ("physics", (), {"above": "Clearly better than guessing", "near": "Close to guessing", "control": "A simple check did as well"}),
    "prediction-planning": ("planning", (), {"yes": "Better prediction, better plans", "no": "Better prediction did not mean better plans",
                                             "mixed": "Only a weak link"}),
    "collapse": ("collapse", (), {"mattered": "Removing the safeguard caused collapse", "unneeded": "It did not collapse without it",
                                  "not-enough": "It collapsed even with it"}),
}
SAFEGUARDS = ("spread term", "slow copy", "task signal", "rebuilding", "other", "several")
STATES = ("collapsed", "partly", "fine")
WORDS = {"finding": 35, "setting": 25, "setup": 40}


# ---- Numbers ---------------------------------------------------------------

def number(text):
    """A printed number as a float, or None for a name such as ViT-L."""
    try:
        value = float(str(text).replace(",", "").replace("−", "-").replace("–", "-"))
    except ValueError:
        return None
    return value if math.isfinite(value) else None


def flat(text):
    return re.sub(r"(?<=\d),(?=\d{3}\b)", "", text.replace("−", "-").replace("–", "-"))


def printed(value, text, pdf=False):
    """Is this number (or level name) in the paper? arXiv's web pages often print a formula twice: 81.681.6."""
    if number(value) is None:
        return squash(value) in squash(text)
    n = flat(str(value)).lstrip("+")
    if re.search(rf"(?<![\d.]){re.escape(n)}(?!\d|\.\d)", text) or n + n in text:
        return True
    # PDF extraction can split a number with spaces.
    return pdf and bool(re.search(rf"(?<![\d.]){re.escape(n)}(?!\d|\.\d)", re.sub(r"(?<=[\d.]) (?=[\d.])", "", text)))


def numbers_in(r):
    shape = TOPICS[r["topic"]][0]
    if shape == "compare":
        vals = [r[k] for k in ("jepa", "other") if r.get(k) is not None]
        if r.get("relative_pct") is not None:
            vals.append(r["relative_pct"])
        return vals
    if shape == "series":
        return [x[k] for x in r["levels"] for k in ("at", "score")]
    if shape == "physics":
        return [r[k] for k in ("score", "chance", "control", "p_value") if r.get(k) is not None]
    if shape == "planning":
        return [r["correlation"]] if r.get("correlation") is not None else [p[k] for p in r["pairs"] for k in ("prediction", "success")]
    return []


def catalogue_records():
    """First-capture includes plus remaining added papers."""
    papers = dict(records())
    for row in read(ROOT / "catalogue" / "added.json")["papers"]:
        papers[row["id"]] = row
    return papers


def catalogue_text(record):
    """Cached full text for a first-capture or added paper."""
    names = []
    if record.get("arxiv"):
        names.append(f'{record["arxiv"]}v{record["version"]}.txt' if record.get("version") else f'{record["arxiv"]}.txt')
        names.append(f'{record["arxiv"]}.txt')
    if record.get("version") and record.get("id"):
        names.append(f'{record["id"]}v{record["version"]}.txt')
    if record.get("id"):
        names.append(f'{record["id"]}.txt')
    for name in names:
        path = FULLTEXT / name
        if path.exists():
            return PAGE.sub("", path.read_text(encoding="utf-8"))
    return text_of(record) if record.get("version") and record.get("id") in records() else None


# ---- Checks ----------------------------------------------------------------

def check_record(r, text):
    """Structure, word limits, an exact quote, and every number present in the paper. Not meaning."""
    require(r.get("topic") in TOPICS, f'unknown topic {r.get("topic")}')
    shape, kinds, _ = TOPICS[r["topic"]]
    for field in ("setup", "finding", "setting", "quote", "where", "measure"):
        require(isinstance(r.get(field), str) and r[field].strip(), f"missing {field}")
    require(type(r.get("main")) is bool, "main must be true or false")
    for field, limit in WORDS.items():
        require(len(r[field].split()) <= limit, f"{field} is over {limit} words")
    for field in ("higher_is_better", "own_method"):
        require(type(r.get(field)) is bool, f"{field} must be true or false")
    require(20 <= len(r["quote"]) <= 420, "quote must be 20 to 420 characters")
    require(squash(r["quote"]) in squash(text), "quote not found in the paper")
    if r.get("quote2") is not None:
        require(isinstance(r["quote2"], str) and 20 <= len(r["quote2"]) <= 420, "quote2 must be 20 to 420 characters")
        require(squash(r["quote2"]) in squash(text), "quote2 not found in the paper")
    if shape == "compare":
        require(r.get("other_kind") in kinds, f"other_kind must be one of {kinds}")
        require(str(r.get("other_name", "")).strip(), "missing other_name")
        for field in ("same_test", "same_training"):
            require(r.get(field) in ("yes", "no", "unclear"), f"{field} must be yes, no or unclear")
        require(type(r.get("add_on")) is bool, "add_on must be true or false")
        require(all(type(r.get(k)) is int and r[k] >= 0 for k in ("wins", "ties", "total")) and r["wins"] + r["ties"] <= r["total"] >= 1,
                "bad wins, ties or total")
        if r.get("relative_pct") is not None:
            require(r["topic"] == "less-compute", "relative_pct is only for less-compute")
            require(number(r["relative_pct"]) is not None, "relative_pct must be a plain number")
            require(r.get("relative_dir") in ("slower_or_more", "faster_or_less"), "bad relative_dir")
        elif r["jepa"] is None and r["other"] is None:
            require(r["total"] > 1, "one test needs both scores")
        else:
            require(None not in (number(r["jepa"]), number(r["other"])), "scores must be plain numbers, or both null")
        if r["topic"] == "less-compute":
            require(r.get("quality") in ("better", "similar", "worse", "unknown"), "quality must be better, similar, worse or unknown")
    elif shape == "series":
        least = 3 if r["topic"] == "scale" else 2
        require(str(r.get("varied", "")).strip() and len(r.get("levels", [])) >= least, f"needs varied and at least {least} levels")
        require(all(number(x["score"]) is not None for x in r["levels"]), "scores must be plain numbers")
        at = [number(x["at"]) for x in r["levels"]]
        require(None in at or at == sorted(at), "levels must run from smallest to largest")
        require(len({str(x["at"]) for x in r["levels"]}) == len(r["levels"]), "a level is listed twice")
        if r["topic"] == "long-plans":
            require(r.get("horizon_kind") in ("lookahead", "goal_distance"), "long-plans needs horizon_kind: lookahead or goal_distance")
            if r.get("beats_persistence") is not None:
                require(r["beats_persistence"] in ("yes", "no", "mixed", "not_reported"), "bad beats_persistence")
    elif shape == "physics":
        if r.get("score") is None and r.get("p_value") is not None:
            require(number(r["p_value"]) is not None, "p_value must be a plain number")
            require(r.get("p_direction") in ("above", "near"), "p_direction must be above or near")
        else:
            require(number(r.get("score")) is not None, "score must be a plain number")
            require(any(number(r.get(k) or "") is not None for k in ("chance", "control")), "needs chance or a control")
    elif shape == "planning":
        require(r.get("prediction_is") in ("error", "quality"), "prediction_is must be error or quality")
        if r.get("correlation") is None:
            require(len(r.get("pairs") or []) >= 3, "needs a correlation or at least three pairs")
            require(all(number(p[k]) is not None for p in r["pairs"] for k in ("prediction", "success")), "pairs must be plain numbers")
        else:
            require(number(r["correlation"]) is not None and abs(number(r["correlation"])) <= 1, "bad correlation")
    else:
        require(r.get("safeguard") in SAFEGUARDS and r.get("without") in STATES and r.get("with") in STATES, "bad safeguard or state")
    pdf, plain = "[[page" in text, flat(text)
    lost = [n for n in numbers_in(r) if not printed(n, plain, pdf)]
    require(not lost, f"numbers not found in the paper: {lost}")


def check_reading(reading, papers, texts=catalogue_text):
    """Returns the problems in one paper's reading, as text."""
    pid = reading.get("paper")
    if pid not in papers:
        return [f"{pid}: not an included paper"]
    data = reading.get("data") or []
    bad = [] if data and set(data) <= set(DATA) and (len(data) == 1 or DATA[-1] not in data) else [f"{pid}: bad data"]
    by_topic = {}
    for r in reading["results"]:
        by_topic.setdefault(r.get("topic"), []).append(r)
    for topic, rows in by_topic.items():
        mains = [r for r in rows if r.get("main") is True]
        if len(mains) != 1:
            bad.append(f"{pid}/{topic}: need exactly one main result")
    if not str(reading.get("skipped", "")).strip():
        bad.append(f"{pid}: say what was skipped")
    text = (texts(papers[pid]) or "") + "\n" + papers[pid]["abstract"]
    for r in reading["results"]:
        try:
            check_record(r, text)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            bad.append(f'{pid}/{r.get("topic")}: {error!s}')
    return bad


# ---- Sorting ---------------------------------------------------------------

def side(r):
    """The written rules in RESULTS.md. `unclear` is an answer, not a failure."""
    shape = TOPICS[r["topic"]][0]
    sign = 1 if r["higher_is_better"] else -1
    if shape == "compare":
        if r["same_test"] != "yes" or (r["topic"] in ("pixels", "less-data") and r["same_training"] == "no"):
            return "unclear"
        if r.get("relative_pct") is not None:
            got = "behind" if r["relative_dir"] == "slower_or_more" else "ahead"
        elif r["total"] > 1:
            losses = r["total"] - r["wins"] - r["ties"]
            got = "ahead" if r["wins"] >= .75 * r["total"] else "behind" if losses >= .75 * r["total"] else "mixed"
        else:
            ours, theirs = number(r["jepa"]), number(r["other"])
            level = r["ties"] or abs(ours - theirs) <= .01 * max(abs(ours), abs(theirs))
            got = "mixed" if level else "ahead" if (ours - theirs) * sign > 0 else "behind"
        if r["topic"] == "less-compute" and got == "ahead":
            return {"worse": "mixed", "unknown": "unclear"}.get(r["quality"], "ahead")
        return got
    if shape == "series":
        scores = [number(x["score"]) * sign for x in r["levels"]]
        if r["topic"] == "long-plans":
            return "drifts" if scores[0] - scores[-1] > .1 * abs(scores[0]) else "holds"
        if len(scores) < 3:
            return "unclear"
        if scores[-1] <= max(scores[:-1]):
            return "stops"
        at = [number(x["at"]) for x in r["levels"]]
        doublings = ([math.log2(b / a) for a, b in zip(at, at[1:])] if None not in at and min(at) > 0 else [1] * (len(at) - 1))
        gains = [b - a for a, b in zip(scores, scores[1:])]
        earlier = sum(gains[:-1]) / sum(doublings[:-1])
        return "shrinks" if gains[-1] / doublings[-1] < earlier / 2 else "helps"
    if shape == "physics":
        if r.get("score") is None and r.get("p_value") is not None:
            return r["p_direction"]
        score, chance, control = (number(r[k]) if r.get(k) is not None else None for k in ("score", "chance", "control"))
        if chance is None and control is None:
            return "unclear"
        if control is not None and (control - score) * sign >= 0:
            return "control"
        if chance is not None and r["higher_is_better"]:
            best = 1 if max(score, chance) <= 1 else 100
            if score - chance <= .1 * (best - chance):
                return "near"
        return "above"
    if shape == "planning":
        turn = 1 if r["prediction_is"] == "quality" else -1
        if r.get("correlation") is not None:
            c = number(r["correlation"]) * turn
            return "yes" if c > .5 else "no" if c < .2 else "mixed"
        got = [(number(p["prediction"]) * turn, number(p["success"]) * sign) for p in r["pairs"]]
        agree = [(a[0] - b[0]) * (a[1] - b[1]) > 0 for a, b in combinations(got, 2) if a[0] != b[0] and a[1] != b[1]]
        if not agree:
            return "unclear"
        share = sum(agree) / len(agree)
        return "yes" if share >= .75 else "no" if share <= .5 else "mixed"
    if r["with"] != "fine":
        return "not-enough"
    return "unneeded" if r["without"] == "fine" else "mattered"


def label(topic, name):
    return TOPICS[topic][2].get(name, "Unclear")


# ---- The trial -------------------------------------------------------------

def choose_trial(papers, board, seed=20261229):
    """30 papers at random, so the full run can be estimated, plus 10 from today's board, so the two can be compared."""
    rng = random.Random(seed)
    ready = sorted(p for p in papers if text_of(papers[p]))
    doubted = ["2612.06223", "2610.10571"]
    known = doubted + rng.sample(sorted(board & set(ready) - set(doubted)), 8)
    return rng.sample([p for p in ready if p not in board], 30), known


def trial(per_pack=5):
    papers = records()
    board = {e["paper"] for q in read(ROOT / "questions.json") for e in q["evidence"]}
    fresh, known = choose_trial(papers, board)
    ids = fresh + known
    random.Random(1).shuffle(ids)
    WORK.mkdir(parents=True, exist_ok=True)
    packs = [ids[i:i + per_pack] for i in range(0, len(ids), per_pack)]
    size = {p: len(text_of(papers[p])) for p in ids}
    (WORK / "trial.json").write_text(json.dumps({"random": fresh, "from_board": known, "packs": packs, "characters": size}, indent=1))
    for i, pack in enumerate(packs, 1):
        print(i, " ".join(f'{p}v{papers[p]["version"]}' for p in pack), sum(size[p] for p in pack) // 1000, "k characters")


def readings(reader):
    out = {}
    for path in sorted(WORK.glob(f"{reader}-[0-9]*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                x = json.loads(line)
                require(x["paper"] not in out, f'{path.name}: {x["paper"]} answered twice')
                out[x["paper"]] = x
    return out


def pairs():
    """{(paper, topic): {reader: record}} for papers that both readers finished."""
    read_by = {r: readings(r) for r in READERS}
    both = set(read_by["a"]) & set(read_by["b"])
    out = defaultdict(dict)
    for reader, papers in read_by.items():
        for pid in both:
            for r in papers[pid]["results"]:
                if r.get("main", True):
                    out[pid, r["topic"]][reader] = r
    return dict(out), sorted(both)


def compare():
    found, papers = pairs()
    both = {k: v for k, v in found.items() if len(v) == 2}
    same = [k for k, v in both.items() if side(v["a"]) == side(v["b"])]
    print(len(papers), "papers;", len(found), "paper-topic results;", len(both), "found by both;", len(same), "of those on the same side")
    for topic in TOPICS:
        keys = [k for k in found if k[1] == topic]
        two = [k for k in keys if k in both]
        print(f"  {topic:20s} found by either {len(keys):3d}, by both {len(two):3d}, same side {sum(k in same for k in two):3d}",
              dict(Counter(label(topic, side(both[k]['a'])) for k in two if k in same)))
    return found, both, same


# ---- Planted mistakes ------------------------------------------------------

def facts(r):
    """What the auditor sees: the recorded facts without the reader's prose, which would give a planted mistake away."""
    return {k: v for k, v in r.items() if k not in ("finding", "setting", "own_method")}


def nearby_number(value, text, rng):
    """Another number printed close to this one: the kind of slip a reader makes in a table."""
    plain = flat(text)
    at = plain.find(flat(str(value)))
    if at < 0 or number(value) is None:
        return None
    shape = len(str(value).split(".")[1]) if "." in str(value) else 0
    near = re.findall(r"(?<![\d.])\d+(?:\.\d+)?(?!\d|\.\d)", plain[max(0, at - 250):at + 250])
    near = [n for n in near if n != flat(str(value)) and (len(n.split(".")[1]) if "." in n else 0) == shape
            and .3 < number(n) / (abs(number(value)) or 1) < 3]
    return rng.choice(near) if near else None


def spoil(r, text, rng):
    """One realistic mistake that still passes check_record. Returns (record, what was done) or None."""
    shape = TOPICS[r["topic"]][0]
    bad = copy.deepcopy(r)
    ways = {"compare": ["swap", "flip", "cell"], "series": ["reverse", "cell", "flip"], "physics": ["cell"],
            "planning": ["swap"], "collapse": ["swap", "kind"]}[shape]
    rng.shuffle(ways)
    for way in ways:
        if way == "swap" and shape == "compare" and r["jepa"] != r["other"]:
            bad.update(jepa=r["other"], other=r["jepa"], wins=r["total"] - r["wins"] - r["ties"])
        elif way == "swap" and shape == "planning" and r.get("pairs") and r["pairs"][0]["success"] != r["pairs"][-1]["success"]:
            bad["pairs"][0]["success"], bad["pairs"][-1]["success"] = r["pairs"][-1]["success"], r["pairs"][0]["success"]
        elif way == "swap" and shape == "collapse" and r["with"] != r["without"]:
            bad.update({"with": r["without"], "without": r["with"]})
        elif way == "kind":
            bad["safeguard"] = rng.choice([s for s in SAFEGUARDS[:3] if s != r["safeguard"]])
        elif way == "flip":
            bad["higher_is_better"] = not r["higher_is_better"]
        elif way == "reverse" and r["levels"][0]["score"] != r["levels"][-1]["score"]:
            for x, score in zip(bad["levels"], [x["score"] for x in reversed(r["levels"])]):
                x["score"] = score
        elif way == "cell":
            place = {"compare": (bad, "jepa"), "physics": (bad, "score")}.get(shape) or (bad["levels"][-1], "score")
            other = place[0][place[1]] is not None and nearby_number(place[0][place[1]], text, rng)
            if not other:
                continue
            place[0][place[1]] = other
        else:
            continue
        try:
            check_record(bad, text)
        except ValueError:
            bad = copy.deepcopy(r)
            continue
        return bad, way
    return None


def sheet(per_sheet=14, share=.35, seed=7):
    """Agreed records, some of them spoiled. The key stays in a separate file the auditor is told not to open."""
    rng, papers = random.Random(seed), records()
    found, both, same = compare()
    keys = sorted(same)
    rng.shuffle(keys)
    want, rows, key = round(len(keys) * share), [], {}
    for pid, topic in keys:
        r, done = both[pid, topic]["a"], None
        if sum(v != "genuine" for v in key.values()) < want:
            done = spoil(r, (text_of(papers[pid]) or "") + "\n" + papers[pid]["abstract"], rng)
        r, way = done or (r, "genuine")
        name = f"{pid}/{topic}"
        key[name] = way
        rows.append({"id": name, "file": f'pilot/fulltext/{pid}v{papers[pid]["version"]}.txt', **facts(r), "sorted_as": label(topic, side(r))})
    rng.shuffle(rows)
    for old in WORK.glob("sheet-*.jsonl"):
        old.unlink()
    for i in range(0, len(rows), per_sheet):
        (WORK / f"sheet-{i // per_sheet + 1}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows[i:i + per_sheet]), encoding="utf-8")
    (WORK / "sheet-key.json").write_text(json.dumps(key, indent=1))
    print(len(rows), "records on", -(-len(rows) // per_sheet), "sheets;", dict(Counter(key.values())))


def disputes(per_sheet=12):
    """Results where the readers chose different sides, or only one of them recorded anything."""
    papers, (found, both, same) = records(), compare()
    rows = [{"id": f"{pid}/{topic}", "file": f'pilot/fulltext/{pid}v{papers[pid]["version"]}.txt', "a": got.get("a"), "b": got.get("b")}
            for (pid, topic), got in sorted(found.items()) if (pid, topic) not in same]
    for i in range(0, len(rows), per_sheet):
        (WORK / f"dispute-{i // per_sheet + 1}.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows[i:i + per_sheet]), encoding="utf-8")
    print(len(rows), "to settle on", -(-len(rows) // per_sheet), "sheets")


def verdicts():
    return {x["id"]: x for path in sorted(WORK.glob("verdict-[0-9]*.jsonl"))
            for x in map(json.loads, filter(str.strip, path.read_text(encoding="utf-8").splitlines()))}


def score():
    key, got = json.loads((WORK / "sheet-key.json").read_text()), verdicts()
    planted = [k for k, v in key.items() if v != "genuine" and k in got]
    genuine = [k for k, v in key.items() if v == "genuine" and k in got]
    caught = [k for k in planted if got[k]["verdict"] == "hold"]
    doubted = [k for k in genuine if got[k]["verdict"] == "hold"]
    print(f"caught {len(caught)} of {len(planted)} planted mistakes; held {len(doubted)} of {len(genuine)} genuine records")
    for k in planted:
        if k not in caught:
            print("  missed", k, key[k])
    for k in doubted:
        print("  held", k, "-", got[k]["reason"][:220])
    return {"planted": len(planted), "caught": len(caught), "genuine": len(genuine), "held": len(doubted)}


# ---- The settled file ------------------------------------------------------

def settle():
    """Agreed records the auditor did not hold, plus disagreements the auditor settled. The rest is kept as held."""
    papers, (found, _) = records(), pairs()
    checked = verdicts()
    key = json.loads((WORK / "sheet-key.json").read_text()) if (WORK / "sheet-key.json").exists() else {}
    fixed = {}
    for path in sorted(WORK.glob("settled-[0-9]*.jsonl")):
        for line in filter(str.strip, path.read_text(encoding="utf-8").splitlines()):
            x = json.loads(line)
            fixed[x["id"]] = x
    rows = []
    for (pid, topic), got in sorted(found.items()):
        name, sides = f"{pid}/{topic}", {side(r) for r in got.values()}
        row = {"id": name, "paper": pid, "version": papers[pid]["version"], "rubric": RUBRIC}
        choice = fixed.get(name)
        if choice:
            record = got.get(choice["choice"]) if choice["choice"] in READERS else choice.get("record")
            status, reason = ("settled" if record else "held"), choice["reason"]
        elif len(got) == 2 and len(sides) == 1:
            held = key.get(name) == "genuine" and checked.get(name, {}).get("verdict") == "hold"
            record, status, reason = got["a"], "held" if held else "agreed", checked[name]["reason"] if held else ""
        else:
            record, status, reason = None, "held", "the readers disagreed and nobody has settled it"
        if record:
            check_record(record, (text_of(papers[pid]) or "") + "\n" + papers[pid]["abstract"])
            row.update(record, side=side(record))
        rows.append({**row, "topic": topic, "status": status, **({"reason": reason} if reason else {})})
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(len(rows), "results:", dict(Counter(r["status"] for r in rows)))


def main(argv):
    command, *rest = argv or [""]
    if command == "check":
        papers = catalogue_records()
        rows = [json.loads(x) for x in Path(rest[0]).read_text(encoding="utf-8").splitlines() if x.strip()]
        bad = [b for x in rows for b in check_reading(x, papers)]
        print("\n".join(["fix: " + b for b in bad] + [f"{len(rows)} papers, {sum(len(x['results']) for x in rows)} results, {len(bad)} problems"]))
    elif command in ("trial", "compare", "sheet", "disputes", "score", "settle"):
        globals()[command]()
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
