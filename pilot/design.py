"""Design-choice labels for the JEPA and Beyond explorer (jepa-design/3).

Usage:
  python3 -B pilot/design.py sample
  python3 -B pilot/design.py packs <ids.txt> <prefix> <batch>
  python3 -B pilot/design.py check <out-prefix...>
  python3 -B pilot/design.py settle <out-prefix...>

Readers write one JSON object per paper to catalogue/work/<prefix>-N.jsonl.
Quotes are checked against the title, abstract and cached full text. Settled
labels keep disagreement visible instead of guessing.
"""
import json
import re
import sys
from collections import Counter
from itertools import permutations
from pathlib import Path

import labels as L
import modality as M
from evidence import read, squash

RUBRIC = "jepa-design/3"
PARTS = ("prediction", "condition", "target_encoder", "gradient_to_target", "anti_collapse", "evaluated_on")
PART_LABELS = {
    "prediction": "Prediction",
    "condition": "Condition",
    "target_encoder": "Target encoder",
    "gradient_to_target": "Gradient to target",
    "anti_collapse": "Anti-collapse term",
    "evaluated_on": "Evaluated on",
}
VALUES = {
    "prediction": ("Masked region", "Future state", "Another view", "Another modality", "Other", "Not stated"),
    "condition": ("Action", "Text", "Position or mask", "Other", "None", "Not stated"),
    "target_encoder": ("Moving-average copy", "Same encoder", "Frozen pretrained", "Other", "Not stated"),
    "gradient_to_target": ("Blocked", "Flows through", "Not applicable (frozen)", "Not stated"),
    "anti_collapse": ("SIGReg", "Variance/covariance", "Contrastive", "Other",
                      "Stop-gradient or EMA only", "None used", "Not stated"),
    "evaluated_on": ("Recognition or probing", "Planning or control", "Forecasting", "Generation", "Other", "Not stated"),
}
BASIS_VALUES = ("explicit", "inferred", "")
SCOPES = ("Own model", "Study of models", "Theory or survey", "Unclear")
DISAGREED = "Readers disagreed"
ARCHITECTURE_ONLY = "Stop-gradient or EMA only"
# Whole-word patterns that point at the passage settling each part.
EVIDENCE = {
    "prediction": r"predict(?:s|ed|ing)? (?:the |all |its |their |an? )?(?:\w+[ -]){0,3}(?:embeddings?|representations?|latents?|states?|views?|features?|targets?)|(?:prediction|predictive) loss|global views?|masked (?:regions?|patches|tokens|blocks)",
    "condition": r"condition(?:ed|ing|s)?(?: on)?|mask tokens?|positional (?:embeddings?|encodings?)|(?:actions?|instructions?|prompts?|goals?)(?: \w+){0,3} (?:predictor|encoder)|predictor (?:takes|receives|input)",
    "target_encoder": r"target[ -]encoders?|teachers?|EMA|exponential moving average|momentum encoder|shared (?:encoder|weights)|(?:same|single) encoder|frozen (?:encoder|teacher|target|\w+ encoder)",
    "gradient_to_target": r"stop[- ]?grad(?:ients?)?|sg\s?\(|detach(?:ed)?|gradients? (?:flows?|propagat\w+|through)|backpropagat\w+|end-to-end",
    "anti_collapse": r"collapse|SIGReg|VICReg|Barlow Twins|variance[- ](?:invariance[- ])?covariance|InfoNCE|contrastive|regulari[sz](?:er|ers|ation)|(?:total|overall|final|full|training) (?:loss|objective)",
    "evaluated_on": r"linear prob(?:e|es|ing)|attentive prob(?:e|es|ing)|fine-tun\w+|classification|retrieval|segmentation|planning|success rate|MPC|forecast\w*|rollouts?|generation|question answering|anomaly detection",
}
METHOD_HEAD = re.compile(r"method|approach|objective|loss|training|architecture|model|predict|target|framework|encoder|formulation|overview|collapse|regulari|jepa", re.I)
OTHER_HEAD = re.compile(r"related|background|introduction|conclusion|discussion|limitation|acknowledg|future work|broader|ablat|implication", re.I)
NUMBERED_HEAD = re.compile(r"(?m)^[ \t]*(?:\d+(?:\.\d+)*\.?|[IVX]+\.?|[A-H](?:\.\d+)*\.?)[ \t]+([A-Z][^\n]{2,80})$")
PACK_LIMIT = 24000
HERE = M.HERE
WORK = M.WORK


def records():
    return M.records()


def has_fulltext(pid):
    return M.text_for(pid) is not None


def select_sample():
    """The papers to label, one arXiv ID per line in design_ids.txt; # starts a comment."""
    lines = (HERE / "design_ids.txt").read_text(encoding="utf-8").splitlines()
    ids = [line.split("#")[0].strip() for line in lines]
    return [pid for pid in ids if pid]


def body_text(text):
    """The paper without its contents list or its reference list. Appendices are kept."""
    refs = [m for m in re.finditer(r"(?mi)^[ \t]*(?:\d+\.?[ \t]*)?(?:references|bibliography)[ \t]*$", text)]
    if len(refs) > 1 and refs[0].start() < len(text) * 0.1:
        opening = [m.start() for m in re.finditer(r"(?mi)^[ \t]*abstract\b", text[:int(len(text) * 0.15)])]
        after = [at for at in opening if at > refs[0].end()]
        start = after[0] if after else refs[0].end()
        refs = refs[1:]
    else:
        start = 0
    if not refs:
        return text[start:]
    cut = refs[-1]
    appendix = re.search(r"(?m)^[ \t]*(?:(?:Appendix|Appendices|Supplementary)\b[^\n]{0,80}|A\.?[ \t]+[A-Z][a-z][^\n,.\d]{2,70})$", text[cut.end():])
    tail = text[cut.end() + appendix.start():] if appendix else ""
    return text[start:cut.start()] + "\n" + tail


def _sections(body):
    heads = [(m.start(), m.group(1).strip()) for m in NUMBERED_HEAD.finditer(body)]
    return [(0, "Opening")] + heads if not heads or heads[0][0] else heads


def _windows(body, sections, pattern, want=2, before=300, after=600):
    """The best passages for one part: method and loss sections first, then richest in matching terms."""
    hits = list(re.finditer(r"(?<!\w)(?:" + pattern + r")(?!\w)", body, re.I))
    ranked = []
    for m in hits:
        title = next(name for at, name in reversed(sections) if at <= m.start())
        near = {n.group().lower() for n in hits if m.start() - before <= n.start() <= m.start() + after}
        place = 3 if METHOD_HEAD.search(title) else -3 if OTHER_HEAD.search(title) else 0
        own = bool(re.search(r"\b(?:we|our)\b", body[max(0, m.start() - 150):m.end() + 200], re.I))
        ranked.append((place + min(len(near), 4) + own, -m.start(), title))
    chosen = []
    for score, at, title in sorted(ranked, reverse=True):
        if all(abs(-at - other) > after for other, _ in chosen):
            chosen.append((-at, title))
        if len(chosen) == want:
            break
    return [(title, body[max(0, at - before):at + after]) for at, title in sorted(chosen)]


def design_pack(record, text):
    """Abstract, the start of the method section, and the best passages for each part."""
    parts = [f"=== ABSTRACT ===\n{record['abstract']}"]
    if text:
        body = body_text(text)
        sections = _sections(body)
        named = [(at, name) for at, name in sections if not OTHER_HEAD.search(name)]
        method = next(((at, name) for words in (r"\bmethod|\bapproach\b", r"objective|framework|architecture|model|jepa")
                       for at, name in named if re.search(words, name, re.I)), None)
        if method:
            parts.append(f"=== METHOD STARTS: {method[1]} ===\n{body[method[0]:method[0] + 4500]}")
        else:
            parts.append(f"=== OPENING ===\n{body[:4500]}")
        for part, pattern in EVIDENCE.items():
            for title, passage in _windows(body, sections, pattern):
                parts.append(f"=== FOR {part} (section: {title}) ===\n{passage}")
    return "\n\n".join(parts)[:PACK_LIMIT]


def write_packs(ids, prefix, batch):
    WORK.mkdir(parents=True, exist_ok=True)
    recs = records()
    packs = []
    for pid in ids:
        record = recs[pid]
        path = M.text_path(pid, record["version"])
        packs.append({"id": pid, "title": record["title"], "fulltext": path.name if path else None,
                      "pack": design_pack(record, M.text_for(pid, record["version"]))})
    files = []
    for i in range(0, len(packs), batch):
        name = WORK / f"pack-{prefix}-{i // batch + 1}.md"
        name.write_text("\n\n".join(f"##### PAPER {p['id']}: {p['title']}\nFull text: pilot/fulltext/{p['fulltext']}\n\n{p['pack']}"
                                    for p in packs[i:i + batch]) + "\n", encoding="utf-8")
        files.append(name.name)
    return files


def read_outputs(prefixes):
    readings = {}
    for prefix in prefixes:
        for path in sorted(WORK.glob(f"{prefix}-[0-9]*.jsonl")):
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    x = json.loads(line)
                    readings.setdefault(x["id"], []).append(x)
    return readings


def _haystack(pid):
    record = records()[pid]
    return squash(record["title"] + " " + record["abstract"] + " " + (M.text_for(pid, record["version"]) or ""))


def check_readings(readings):
    bad = []
    for pid, reads in readings.items():
        if pid not in records():
            bad.append((pid, "unknown paper", ""))
            continue
        hay = _haystack(pid)
        for x in reads:
            scope = x.get("scope")
            if scope not in SCOPES:
                bad.append((pid, "bad scope", str(scope)))
                continue
            designs = x.get("designs")
            if not isinstance(designs, list):
                bad.append((pid, "missing designs list", ""))
                continue
            if scope == "Own model" and not designs:
                bad.append((pid, "own model needs >=1 design", ""))
            if scope != "Own model" and designs:
                bad.append((pid, "non-model should have empty designs", str(len(designs))))
            for idx, d in enumerate(designs):
                if not (d.get("name") or "").strip():
                    bad.append((pid, f"design {idx} missing name", ""))
                parts = d.get("parts") or {}
                for part in PARTS:
                    got = parts.get(part) or {}
                    values = got.get("values") or []
                    if not values or any(v not in VALUES[part] for v in values):
                        bad.append((pid, f"d{idx} bad {part} values", str(values)))
                    quote = got.get("quote") or ""
                    basis = got.get("basis", "")
                    if basis not in BASIS_VALUES:
                        bad.append((pid, f"d{idx} bad {part} basis", str(basis)))
                    only_ns = values == ["Not stated"]
                    if only_ns and (quote or (got.get("section") or "").strip()):
                        bad.append((pid, f"d{idx} {part} Not stated should have empty quote/section", quote[:40]))
                    if not only_ns and not quote:
                        bad.append((pid, f"d{idx} missing {part} quote", str(values)))
                    if not only_ns and not basis:
                        bad.append((pid, f"d{idx} missing {part} basis", str(values)))
                    if len(values) > 1 and {"Not stated", "None", "None used", ARCHITECTURE_ONLY} & set(values):
                        bad.append((pid, f"d{idx} {part} mixes an only-value with others", str(values)))
                    if len(quote) > 320:
                        bad.append((pid, f"d{idx} {part} quote too long", str(len(quote))))
                    if quote and (len(" ".join(quote.split())) < 10 or squash(quote) not in hay):
                        bad.append((pid, f"d{idx} unmatched {part} quote", quote[:80]))
                    if quote and not (got.get("section") or "").strip():
                        bad.append((pid, f"d{idx} missing {part} section", quote[:80]))
                    if "Other" in values and not (got.get("other") or "").strip():
                        bad.append((pid, f"d{idx} missing {part} other text", str(values)))
                target, gradient = (_design_part_set(d, p) for p in ("target_encoder", "gradient_to_target"))
                if (target == {"Frozen pretrained"}) != (gradient == {"Not applicable (frozen)"}):
                    bad.append((pid, f"d{idx} frozen target and gradient do not match", f"{target} {gradient}"))
                if target == {"Moving-average copy"} and "Flows through" in gradient:
                    bad.append((pid, f"d{idx} moving-average target cannot receive gradients", ""))
                if _design_part_set(d, "anti_collapse") == {ARCHITECTURE_ONLY} and gradient != {"Blocked"}:
                    bad.append((pid, f"d{idx} {ARCHITECTURE_ONLY} needs a blocked gradient", str(gradient)))
    return bad


def _cohen_kappa(pairs):
    """Cohen's kappa over a list of (label_a, label_b) pairs."""
    n = len(pairs)
    if not n:
        return 1.0
    po = sum(a == b for a, b in pairs) / n
    ca = Counter(a for a, _ in pairs)
    cb = Counter(b for _, b in pairs)
    pe = sum((ca[k] / n) * (cb[k] / n) for k in set(ca) | set(cb))
    if pe >= 1.0:
        return 1.0 if po == 1.0 else 0.0
    return round((po - pe) / (1.0 - pe), 3)


def _design_part_set(design, part):
    return set(((design.get("parts") or {}).get(part) or {}).get("values") or [])


def _name_words(design):
    return set(re.findall(r"[a-z0-9]+", (design.get("name") or "").lower())) - {"jepa", "the", "model", "design", "stage"}


def _similar(a, b):
    """Names first; the labels themselves break ties between similar or unhelpful names."""
    wa, wb = _name_words(a), _name_words(b)
    name = len(wa & wb) / len(wa | wb) if wa | wb else 0
    same = sum(_design_part_set(a, p) == _design_part_set(b, p) for p in PARTS) / len(PARTS)
    return 2 * name + same


def match_designs(first, other):
    """Reorder another reader's designs to line up with the first reader's. Counts must be equal."""
    best = max(permutations(range(len(other))), key=lambda order: sum(_similar(first[i], other[j]) for i, j in enumerate(order)))
    return [other[j] for j in best]


def _part_pairs(a, b, part):
    """Matched designs when both readers found the same number; otherwise the paper as a whole."""
    da, db = a.get("designs") or [], b.get("designs") or []
    if da and len(da) == len(db):
        return [(_design_part_set(x, part), _design_part_set(y, part)) for x, y in zip(da, match_designs(da, db))]
    return [(_paper_part_set(a, part), _paper_part_set(b, part))]


def _paper_part_set(read_, part):
    out = set()
    for d in read_.get("designs") or []:
        out.update(_design_part_set(d, part))
    return out


def agreement(readings, ids):
    """Per-part and per-value raw agreement, Cohen's kappa, and confused pairs."""
    pairs = [(readings[p][0], readings[p][1]) for p in ids if len(readings.get(p, [])) >= 2]
    if not pairs:
        return {"papers": 0, "scope_exact": 0.0, "design_count_exact": 0.0, "parts": {}}
    scope_pairs = [(a.get("scope"), b.get("scope")) for a, b in pairs]
    count_exact = sum(len(a.get("designs") or []) == len(b.get("designs") or []) for a, b in pairs)
    parts_report = {}
    models = [(a, b) for a, b in pairs if a.get("designs") or b.get("designs")]
    for part in PARTS:
        compared = [pair for a, b in models for pair in _part_pairs(a, b, part)]
        label_pairs = [(tuple(sorted(x)), tuple(sorted(y))) for x, y in compared]
        confused = Counter((", ".join(x) or "∅", ", ".join(y) or "∅") for x, y in label_pairs if x != y)
        per_value = {}
        for v in VALUES[part]:
            votes = [(v in x, v in y) for x, y in compared]
            present = sum(x or y for x, y in votes)
            if present:
                per_value[v] = {"exact": round(sum(x == y for x, y in votes) / len(votes), 3),
                                "kappa": _cohen_kappa(votes), "present_in": present}
        parts_report[part] = {
            "designs": len(compared),
            "exact": round(sum(x == y for x, y in label_pairs) / len(compared), 3) if compared else 0.0,
            "jaccard": round(sum(len(x & y) / len(x | y) if x | y else 1.0 for x, y in compared) / len(compared), 3) if compared else 0.0,
            "kappa": _cohen_kappa(label_pairs),
            "per_value": per_value,
            "confused": [{"a": k[0], "b": k[1], "count": c} for k, c in confused.most_common()],
        }
    return {
        "papers": len(pairs),
        "scope_exact": round(sum(x == y for x, y in scope_pairs) / len(pairs), 3),
        "scope_kappa": _cohen_kappa(scope_pairs),
        "design_count_exact": round(count_exact / len(pairs), 3),
        "parts": parts_report,
    }


def _majority(values):
    n = len(values)
    counts = Counter(values)
    chosen = [v for v, c in counts.items() if c * 2 > n]
    return chosen[0] if len(chosen) == 1 else None


def _settle_part(part, design_reads):
    counts = Counter()
    for d in design_reads:
        counts.update(_design_part_set(d, part))
    chosen = [v for v in VALUES[part] if counts[v] * 2 > len(design_reads)]
    sets = [_design_part_set(d, part) for d in design_reads]
    first_two_equal = len(sets) < 2 or sets[0] == sets[1]
    if chosen:
        if first_two_equal and all(s == sets[0] for s in sets):
            status = "agreed"
        else:
            status = "settled"
    else:
        chosen, status = [DISAGREED], "disagreed"
    gots = [(d.get("parts") or {}).get(part) or {} for d in design_reads]
    quoted = [g for g in gots if g.get("quote")]
    # Prefer the quote of a reader who chose exactly these values, then one who chose some of them.
    best = next((g for g in quoted if set(g["values"]) == set(chosen)), None) or next(
        (g for g in quoted if set(g["values"]) & set(chosen)), None) or {}
    other = next((g["other"] for g in [best] + gots if g.get("other")), "") if "Other" in chosen else ""
    out = {
        "values": chosen,
        "quote": best.get("quote", ""),
        "section": best.get("section", ""),
        "other": other,
        "basis": best.get("basis", ""),
        "status": status,
        # Reader doubt or an unsettled conflict — not merely majority-settled.
        "unsure": status == "disagreed" or any(g.get("unsure") for g in gots),
    }
    if not first_two_equal:
        out["reader_values"] = [sorted(s) for s in sets]
    return out


def settle_one(pid, reads):
    record = records()[pid]
    scope = _majority([r.get("scope") for r in reads]) or "Unclear"
    scope_status = "agreed" if len({r.get("scope") for r in reads}) == 1 else (
        "settled" if scope != "Unclear" else "disagreed")
    designs = []
    if scope == "Own model":
        # Majority design count; fall back to first reader's count
        counts = [len(r.get("designs") or []) for r in reads if r.get("scope") == "Own model"]
        n_designs = _majority(counts) or (counts[0] if counts else 1)
        matching_reads = [r for r in reads if len(r.get("designs") or []) == n_designs]
        if not matching_reads:
            matching_reads = [r for r in reads if r.get("designs")]
        first = matching_reads[0]["designs"]
        lined_up = [first] + [match_designs(first, r["designs"]) for r in matching_reads[1:] if len(r["designs"]) == len(first)]
        for idx in range(len(first)):
            d_reads = [found[idx] for found in lined_up]
            name = (d_reads[0].get("name") or f"Design {idx + 1}").strip()
            note = next(((d.get("note") or "").strip() for d in d_reads if (d.get("note") or "").strip()), "")
            settled_parts = {part: _settle_part(part, d_reads) for part in PARTS}
            designs.append({
                "id": f"{pid}#{idx + 1}",
                "name": name,
                "note": note,
                "parts": settled_parts,
            })
    counts_differ = len({len(r.get("designs") or []) for r in reads}) > 1
    return {
        "id": pid,
        "version": record["version"],
        "scope": scope,
        "scope_status": scope_status,
        "designs": designs,
        "readings": len(reads),
        "uncertain": scope_status != "agreed" or counts_differ or any(p["unsure"] for d in designs for p in d["parts"].values()),
        "from_abstract": not has_fulltext(pid),
    }


def settle(prefixes):
    readings = read_outputs(prefixes)
    bad = check_readings(readings)
    if bad:
        raise ValueError(f"{len(bad)} bad design readings: {bad[:5]}")
    sample = select_sample()
    missing = [pid for pid in sample if pid not in readings]
    if missing:
        raise ValueError(f"missing readings: {missing}")
    settled = {pid: settle_one(pid, readings[pid]) for pid in sample}
    save = {"rubric": RUBRIC, "sample": sample, "agreement": agreement(readings, sample), "papers": settled}
    L.save("design_readings.json", {"rubric": RUBRIC, "sample": sample, "readings": readings})
    L.save("design.json", save)
    return settled, save["agreement"]


def load_design():
    path = HERE / "design.json"
    return read(path) if path.exists() else {"rubric": RUBRIC, "sample": [], "agreement": {}, "papers": {}}


def main(argv):
    if not argv:
        raise SystemExit(__doc__)
    command, rest = argv[0], argv[1:]
    if command == "sample":
        print(json.dumps(select_sample(), indent=1))
    elif command == "packs":
        ids = [x.strip() for x in Path(rest[0]).read_text(encoding="utf-8").splitlines() if x.strip()]
        print(write_packs(ids, rest[1], int(rest[2])))
    elif command == "check":
        bad = check_readings(read_outputs(rest))
        print(f"{len(bad)} bad")
        for row in bad[:30]:
            print(row)
    elif command == "settle":
        settled, agree = settle(rest)
        print(len(settled), json.dumps(agree, indent=1))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
