"""Settle catalogue labels from independent readings, and load the checked result.

`python3 -B pilot/labels.py` rebuilds labels.json and agreement.json from readings.json.
"""
import json
import re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent / "catalogue"
FIELDS = {
    "role": ("Core", "Extension", "Investigation"),
    "idea": ("Architecture", "Targets", "Collapse", "Planning", "Application", "Theory", "Evaluation"),
    "family": ("I-JEPA", "V-JEPA", "LeJEPA", "Other named", "Not stated"),
}
MODALITIES = ("Image", "Video", "Audio", "Language", "Action", "3D", "Structured", "Other", "Unspecified")
# Stored v2 forms in modalities.json (jepa-labels/2). Public chart uses PUBLIC_MODES (2.1).
MODES = ("Image", "Video", "Audio", "Text", "3D", "Time series", "Graph or molecule", "Table", "State vector", "Action", "Other", "Not stated")
PUBLIC_MODES = ("Image", "Video", "Audio", "Text", "3D", "Time series", "Structured", "Other", "Not stated")
USES = ("encoded", "predicted", "condition")
MODALITY_SOURCES = ("everyday camera", "medical imaging", "brain or body signals", "robot or simulator",
                    "remote sensing", "physics, chemistry or materials", "other scientific instrument", "other")
# Stored form → (public form or None to drop from chart, optional subtype).
PUBLIC_FORM = {
    "Image": ("Image", None), "Video": ("Video", None), "Audio": ("Audio", None), "Text": ("Text", None),
    "3D": ("3D", None), "Time series": ("Time series", None), "Other": ("Other", None), "Not stated": ("Not stated", None),
    "Table": ("Structured", "table"), "Graph or molecule": ("Structured", "graph_or_molecule"),
    "State vector": ("Structured", "state_vector"), "Action": (None, None),
}
LEGACY_FORM = {"Image": "Image", "Video": "Video", "Audio": "Audio", "Language": "Text", "Action": "Action",
               "3D": "3D", "Structured": "Other", "Other": "Other", "Unspecified": "Not stated"}
KINDS = ("Conference", "Workshop", "Journal")
PENDING = re.compile(r"submitted to|under review|in submission|submission to", re.I)
ACCEPTED = re.compile(r"accept|publish|to appear|camera[- ]ready|in proceedings|presented at", re.I)
REPOSITORY = re.compile(r"zenodo|ssrn|figshare|researchgate|techrxiv|openreview preprint|^arxiv", re.I)


def load(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def save(name, value):
    (HERE / name).write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def venue_ok(venue):
    """A tag needs a stated venue; a pending submission or a repository is not one."""
    text = venue["statement"]
    return bool(text.strip()) and venue["kind"] in KINDS and not REPOSITORY.search(venue["label"]) \
        and not REPOSITORY.search(text) and (not PENDING.search(text) or bool(ACCEPTED.search(text)))


def group(modalities):
    return "Mixed" if len(modalities) > 1 else modalities[0]


def public_of(form):
    """Map a stored v2 form to (public_form_or_None, subtype_or_None)."""
    return PUBLIC_FORM.get(form, ("Other", None))


def enrich_forms(forms):
    """Attach public_form and subtype; keep original form/use/quote for provenance."""
    out = []
    for f in forms:
        public, subtype = public_of(f["form"])
        row = {**f, "public_form": public}
        if subtype:
            row["subtype"] = subtype
        out.append(row)
    return out


def chart_forms(forms):
    """Public encode/predict forms for the chart and filters; Action never counts."""
    primary = []
    for f in forms:
        if f["use"] not in ("encoded", "predicted"):
            continue
        public = f.get("public_form")
        if public is None:
            public, _ = public_of(f["form"])
        if public and public not in primary:
            primary.append(public)
    if primary:
        return primary
    # Fall back to any non-Action public form (e.g. condition-only papers).
    for f in forms:
        public = f.get("public_form")
        if public is None:
            public, _ = public_of(f["form"])
        if public and public not in primary:
            primary.append(public)
    return primary or ["Not stated"]


def legacy_detail(modalities):
    """Fallback v2 detail mapped from old v1 modalities, used before a full-text label exists."""
    forms, seen = [], set()
    for name in modalities:
        form = LEGACY_FORM.get(name, "Other")
        if form not in seen:
            seen.add(form)
            forms.append({"form": form, "use": "encoded", "quote": "", "section": ""})
    return forms or [{"form": "Not stated", "use": "encoded", "quote": "", "section": ""}]


def majority(values):
    value, votes = Counter(values).most_common(1)[0]
    return value if votes * 2 > len(values) else None


def settle(reads):
    """One label from one to three readings. An unsettled field is reported, not guessed."""
    first, *rest = reads
    decision = majority([r["decision"] for r in reads]) or "hold"
    out = {"decision": decision, "readings": len(reads)}
    if decision != "include":
        return out
    kept = [r for r in reads if r["decision"] == "include"]
    for field in FIELDS:
        out[field] = majority([r[field] for r in kept]) or "Unclear"
    sets = [set(r["modalities"]) for r in kept]
    if len(kept) > 1:
        # The Image/Video rule was written after the first reading, so later readings decide it.
        later = [set(r["modalities"]) for r in rest if r["decision"] == "include"]
        if first["decision"] == "include" and later:
            sets[0] = (sets[0] - {"Image", "Video"}) | (later[-1] & {"Image", "Video"})
    chosen = [m for m in MODALITIES if sum(m in s for s in sets) * 2 > len(sets)]
    if len(chosen) > 1 and "Unspecified" in chosen:
        chosen.remove("Unspecified")
    out["modalities"] = chosen or ["Unspecified"]
    return out


def kappa(a, b):
    n = len(a)
    seen = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    chance = sum(ca[k] * cb[k] for k in ca) / n / n
    return round(seen, 3), round((seen - chance) / (1 - chance), 2) if chance < 1 else 1.0


def agreement(readings, ids):
    """Raw agreement between the first two readings, before anything was settled."""
    pairs = [(readings[p][0], readings[p][1]) for p in ids]
    both = [(a, b) for a, b in pairs if a["decision"] == b["decision"] == "include"]
    out = {"papers": len(pairs), "both_included": len(both),
           "decision": kappa([a["decision"] for a, _ in pairs], [b["decision"] for _, b in pairs])}
    for field in FIELDS:
        out[field] = kappa([a[field] for a, _ in both], [b[field] for _, b in both])
    out["modality_group"] = kappa([group(a["modalities"]) for a, _ in both], [group(b["modalities"]) for _, b in both])
    out["modality_exact"] = round(sum(set(a["modalities"]) == set(b["modalities"]) for a, b in both) / len(both), 3)
    return out


def rebuild():
    data = load("readings.json")
    readings = data["readings"]
    save("agreement.json", {name: agreement(readings, data["sets"][name]) for name in ("sample", "uncertain")})
    labels = {pid: settle(reads) for pid, reads in readings.items()}
    save("labels.json", labels)
    return labels


def load_optional(name, default):
    try:
        return load(name)
    except (OSError, ValueError):
        return default


def catalogue(reviewed=(), held=()):
    """Included papers, newest first. Reviewed papers keep their reviewed role.

    Modality comes from the evidence-based v2 labels (modalities.json) when they
    cover every included paper, including the reviewed ones; otherwise the old
    v1 modalities are mapped to v2 forms as a fallback.
    """
    source, labels, venues = load("arxiv.json"), load("labels.json"), load("venues.json")
    known = {p["id"]: p for p in reviewed}
    records = {r["id"]: r for r in source["records"]}
    if len(records) != len(source["records"]) or set(labels) != set(records):
        raise ValueError("Each captured paper needs exactly one label")
    if not set(known) <= set(records) or not set(venues) <= set(records):
        raise ValueError("Reviewed papers and venues must be in the captured records")
    included = {pid for pid in records if pid not in held
                and (labels[pid]["decision"] == "include" or pid in known)}
    v2 = load_optional("modalities.json", {})
    use_v2 = included <= set(v2)
    papers = []
    for pid, record in records.items():
        label = dict(labels[pid])
        if pid in known:
            label.update(decision="include", role=known[pid]["role"])
            if not label.get("modalities"):
                label["modalities"] = known[pid]["modalities"]
            for field in ("idea", "family"):
                label.setdefault(field, "Unclear")
        if pid in held or label["decision"] != "include":
            continue
        for field, allowed in FIELDS.items():
            if label[field] not in allowed + ("Unclear",):
                raise ValueError(f"{pid}: bad {field}")
        old_modalities = label.get("modalities") or (known[pid]["modalities"] if pid in known else [])
        if not old_modalities or not set(old_modalities) <= set(MODALITIES):
            raise ValueError(f"{pid}: bad modalities")
        if use_v2:
            detail = v2[pid]
            forms, sources = detail["forms"], detail["sources"]
        else:
            forms, sources = legacy_detail(old_modalities), []
        if not forms or any(f["form"] not in MODES or f["use"] not in USES for f in forms):
            raise ValueError(f"{pid}: bad v2 modality forms")
        if any(s not in MODALITY_SOURCES for s in sources):
            raise ValueError(f"{pid}: bad modality sources")
        detail = enrich_forms(forms)
        label.update(modalities=chart_forms(detail), modality_detail=detail)
        venue = venues.get(pid)
        if venue and not venue_ok(venue):
            raise ValueError(f"{pid}: venue has no acceptance or publication statement")
        papers.append({**record, **label, "venue": venue})
    papers.sort(key=lambda p: (p["submitted"], p["id"]), reverse=True)
    screened = Counter("include" if p in {x["id"] for x in papers} else "hold" if p in held else labels[p]["decision"] for p in records)
    return {"papers": papers, "query": source["query"], "captured": source["captured"],
            "total": len(records), "screened": dict(screened), "agreement": load("agreement.json"),
            "modality_agreement": load_optional("modality_agreement.json", {})}


if __name__ == "__main__":
    print(Counter(x["decision"] for x in rebuild().values()))
