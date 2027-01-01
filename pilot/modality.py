"""Evidence-based modality labelling (jepa-labels/2): selection, packs, settling.

Usage:
  python3 pilot/modality.py pilot            select the 60 pilot papers, write packs and the human sheet
  python3 pilot/modality.py packs <ids.txt> <prefix> <batch>   write evidence packs for any id list
  python3 pilot/modality.py check <out-prefix...>             validate quotes in reader outputs
  python3 pilot/modality.py settle <out-prefix...>            merge readings into modalities.json
"""
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

import labels as L
from evidence import FULLTEXT, ROOT, approved, read

HERE = ROOT / "catalogue"
WORK = HERE / "work"
FORMS = ("Image", "Video", "Audio", "Text", "3D", "Time series", "Graph or molecule", "Table", "State vector", "Action", "Other", "Not stated")
USES = ("encoded", "predicted", "condition")
SOURCES = ("everyday camera", "medical imaging", "brain or body signals", "robot or simulator",
           "remote sensing", "physics, chemistry or materials", "other scientific instrument", "other")
HEADING = re.compile(r"(?mi)^\s{0,4}(?:#{1,6}\s*)?(\d+(?:\.\d+){0,2}\.?[ \t]*)?"
                     r"([A-Za-z][^\n]{0,60}?)(?:\s*\n|\s*$)")
METHOD_WORDS = ("method", "approach", "model", "framework", "methodology", "architecture")


def squash(text):
    return " ".join((text or "").split())


def included_ids():
    held = {p["id"] for p in read(ROOT / "screening.json")} - {p["id"] for p in approved()}
    return [p["id"] for p in L.catalogue(approved(), held)["papers"]]


def records():
    return {r["id"]: r for r in L.load("arxiv.json")["records"]}


def text_path(pid, version=None):
    files = sorted(FULLTEXT.glob(f"{pid}v*.txt"))
    exact = FULLTEXT / f"{pid}v{version}.txt"
    return exact if exact.exists() else (files[0] if files else None)


def text_for(pid, version=None):
    path = text_path(pid, version)
    return path.read_text(encoding="utf-8", errors="replace") if path else None


def evidence_pack(record, text):
    parts = [f"=== ABSTRACT ===\n{record['abstract']}"]
    if not text:
        return "\n\n".join(parts)
    heads = []
    for match in HEADING.finditer(text):
        title = match.group(2).strip().lower()
        # Skip the table of contents at the start of the paper.
        if match.start() < len(text) * 0.04:
            continue
        if 1 < len(title) < 70 and title[0].isalpha():
            heads.append((match.start(), title))
    method = next((i for i, t in heads if any(w in t for w in METHOD_WORDS)), None)
    data = next((i for i, t in heads if i != (method or -1) and any(w in t for w in ("experiment", "dataset", "data", "implementation", "evaluation"))), None)
    if method is not None:
        parts.append(f"=== METHOD (from: {text[method:method + 60].splitlines()[0].strip()}) ===\n{text[method:method + 3200]}")
    if data is not None:
        parts.append(f"=== EXPERIMENTS/DATA (from: {text[data:data + 60].splitlines()[0].strip()}) ===\n{text[data:data + 1400]}")
    if method is None and data is None:
        parts.append(f"=== OPENING ===\n{text[:5000]}")
    return "\n\n".join(parts)[:9000]


def write_packs(ids, prefix, batch):
    WORK.mkdir(parents=True, exist_ok=True)
    recs = records()
    packs = []
    for pid in ids:
        record = recs[pid]
        text = text_for(pid, record["version"])
        files = sorted(FULLTEXT.glob(f"{pid}v*.txt"))
        packs.append({"id": pid, "title": record["title"], "abstract": record["abstract"],
                      "fulltext": files[0].name if files else None,
                      "pack": evidence_pack(record, text)})
    files = []
    for i in range(0, len(packs), batch):
        chunk = packs[i:i + batch]
        name = WORK / f"pack-{prefix}-{i // batch + 1}.jsonl"
        name.write_text("".join(json.dumps(p, ensure_ascii=False) + "\n" for p in chunk), encoding="utf-8")
        files.append(name.name)
    return files


def select_pilot(ids):
    old = L.load("labels.json")
    rng = random.Random(20261224)
    structured = [p for p in ids if old[p].get("modalities") == ["Structured"]]
    mixed = [p for p in ids if len(old[p].get("modalities", [])) > 1]
    rest = [p for p in ids if p not in structured and p not in mixed]
    pick = lambda pool, n, force=(): list(force) + rng.sample([p for p in pool if p not in force], n - len(force))
    groups = {"structured": pick(structured, 30, ("2612.28624",) if "2612.28624" in structured else ()),
              "mixed": pick(mixed, 15), "rest": pick(rest, 15)}
    return groups


def human_sheet(pilot):
    rng = random.Random(99)
    chosen = ["2612.28624"] + rng.sample([p for p in pilot if p != "2612.28624"], 19)
    recs = records()
    out = ["# Human modality check (blind)", "",
           "Label each paper from the pack below (or the full text). Do not look at existing labels.",
           "For each form the JEPA encodes or predicts, and any condition form, note: form, use, source, quote.", ""]
    for pid in chosen:
        text = text_for(pid, recs[pid]["version"])
        out += [f"## {pid} — {recs[pid]['title']}", f"https://arxiv.org/abs/{pid}", "",
                evidence_pack(recs[pid], text), "",
                "Forms (form / encoded|predicted|condition / quote): ", "Sources: ", "---", ""]
    (WORK / "human-check.md").write_text("\n".join(out), encoding="utf-8")
    return chosen


def read_outputs(prefixes):
    readings = {}
    for prefix in prefixes:
        for path in sorted(WORK.glob(f"{prefix}-[0-9]*.jsonl")):
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    x = json.loads(line)
                    readings.setdefault(x["id"], []).append(x)
    return readings


def check_quotes(readings):
    recs = records()
    bad = []
    for pid, reads in readings.items():
        hay = squash(recs[pid]["title"] + " " + recs[pid]["abstract"] + " " + (text_for(pid, recs[pid]["version"]) or ""))
        for x in reads:
            for form in x.get("forms", []):
                if squash(form.get("quote", "")) not in hay:
                    bad.append((pid, form.get("form"), form.get("quote", "")[:80]))
                if form.get("form") not in FORMS or form.get("use") not in USES:
                    bad.append((pid, "bad enum", str(form)[:100]))
            for source in x.get("sources", []):
                if source not in SOURCES:
                    bad.append((pid, "bad source", source))
    return bad


def primary(forms):
    return [f["form"] for f in forms if f["use"] in ("encoded", "predicted")]


def group_of(forms):
    names = primary(forms) or [f["form"] for f in forms]
    return "Mixed" if len(set(names)) > 1 else (names[0] if names else "Not stated")


def settle_modality(reads, has_fulltext):
    n = len(reads)
    votes, uses, quotes = Counter(), {}, {}
    for x in reads:
        for form in {f["form"] for f in x.get("forms", [])}:
            votes[form] += 1
        for f in x.get("forms", []):
            uses.setdefault(f["form"], Counter())[f["use"]] += 1
            quotes.setdefault(f["form"], []).append(f)
    chosen = [f for f in FORMS if votes[f] * 2 > n]
    forms = []
    for name in chosen:
        use = uses[name].most_common(1)[0][0] if uses.get(name) else "encoded"
        pool = [f for f in quotes.get(name, []) if f["use"] == use] or quotes.get(name, [])
        best = pool[0] if pool else {"quote": "", "section": "Abstract"}
        forms.append({"form": name, "use": use, "quote": best.get("quote", ""), "section": best.get("section", "")})
    if not forms:
        first = reads[0].get("forms", [{}])[0] if reads and reads[0].get("forms") else {}
        forms = [{"form": "Not stated", "use": "encoded", "quote": first.get("quote", ""), "section": first.get("section", "Abstract")}]
    src_votes = Counter(s for x in reads for s in set(x.get("sources", [])))
    sources = [s for s in SOURCES if src_votes[s] * 2 > n]
    return {"forms": forms, "sources": sources, "readings": n, "from_abstract": not has_fulltext,
            "uncertain": any(x.get("uncertain") for x in reads) or any(votes[f] != n for f in chosen)}


def agreement(readings, ids):
    pairs = [(readings[p][0], readings[p][1]) for p in ids if p in readings and len(readings[p]) >= 2]
    if not pairs:
        return {"papers": 0}
    def group(x):
        return group_of(x.get("forms", []))
    jac = []
    for a, b in pairs:
        sa, sb = set(primary(a.get("forms", []))), set(primary(b.get("forms", [])))
        jac.append(len(sa & sb) / len(sa | sb) if sa | sb else 1.0)
    return {"papers": len(pairs),
            "group": L.kappa([group(a) for a, _ in pairs], [group(b) for _, b in pairs]),
            "primary_exact": round(sum(primary(a.get("forms", [])) == primary(b.get("forms", [])) for a, b in pairs) / len(pairs), 3),
            "primary_jaccard": round(sum(jac) / len(jac), 3),
            "sources_exact": round(sum(set(a.get("sources", [])) == set(b.get("sources", [])) for a, b in pairs) / len(pairs), 3)}


def settle(prefixes, extra_ids=()):
    readings = read_outputs(prefixes)
    recs = records()
    settled = {pid: settle_modality(reads, text_for(pid, recs[pid]["version"]) is not None) for pid, reads in readings.items()}
    pilot = json.loads((WORK / "pilot-ids.json").read_text(encoding="utf-8")) if (WORK / "pilot-ids.json").exists() else {}
    pilot_ids = [p for group in pilot.values() for p in group] if pilot else []
    audit_ids = sorted(set(extra_ids))
    save = {"rubric": "jepa-labels/2", "pilot": agreement(readings, pilot_ids),
            "audit": agreement(readings, audit_ids) if audit_ids else {}, "audit_ids": audit_ids}
    merged = {}
    if (HERE / "modality_readings.json").exists():
        merged = json.loads((HERE / "modality_readings.json").read_text(encoding="utf-8")).get("readings", {})
    for pid, reads in readings.items():
        merged[pid] = reads
    L.save("modality_readings.json", {"rubric": "jepa-labels/2", "readings": merged})
    L.save("modalities.json", settled)
    L.save("modality_agreement.json", save)
    return settled, save


def main():
    if sys.argv[1] == "pilot":
        ids = included_ids()
        groups = select_pilot(ids)
        WORK.mkdir(parents=True, exist_ok=True)
        (WORK / "pilot-ids.json").write_text(json.dumps(groups, indent=1), encoding="utf-8")
        (WORK / "pilot-idlist.txt").write_text("\n".join(p for g in groups.values() for p in g) + "\n", encoding="utf-8")
        human = human_sheet([p for g in groups.values() for p in g])
        files = write_packs([p for g in groups.values() for p in g], "pilot", 30)
        print(groups.keys(), {k: len(v) for k, v in groups.items()}, files, "human:", len(human))
    elif sys.argv[1] == "packs":
        ids = [l.strip() for l in Path(sys.argv[2]).read_text(encoding="utf-8").splitlines() if l.strip()]
        print(write_packs(ids, sys.argv[3], int(sys.argv[4])))
    elif sys.argv[1] == "check":
        bad = check_quotes(read_outputs(sys.argv[2:]))
        print(f"{len(bad)} bad")
        for b in bad[:30]:
            print(b)
    elif sys.argv[1] == "settle":
        audit = []
        if (WORK / "audit-ids.json").exists():
            audit = json.loads((WORK / "audit-ids.json").read_text(encoding="utf-8"))
        settled, save = settle(sys.argv[2:], audit)
        print(len(settled), json.dumps(save))
    elif sys.argv[1] == "all-ids":
        (WORK / "all-idlist.txt").write_text("\n".join(included_ids()) + "\n", encoding="utf-8")
        print(len(included_ids()))


if __name__ == "__main__":
    main()
