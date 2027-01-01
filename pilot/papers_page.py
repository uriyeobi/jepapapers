"""The Papers page: a dot per paper, grouped by use, with search and filters."""
from collections import Counter, defaultdict
from datetime import date
from html import escape as h

from layout import SITE, shell, when

# Chart and tag colors for the remaining reader-facing groups.
COLORS = {
    "use": {"Robots and planning": "#2f6fe0", "Medicine and biology": "#d6336c", "Vision and video": "#f2872f",
            "Theory and training": "#7b4bd1", "Science and engineering": "#1f9d61", "Language": "#0e8fa3",
            "Audio": "#b99300", "Others": "#8c5a2b"},
    # Multi-form papers count in each form (plot legend and filters).
    "modality": {"Image": "#2f6fe0", "Video": "#d6336c", "Time series": "#0e8fa3",
                 "Structured": "#7b4bd1", "Text": "#1f9d61", "Audio": "#b99300", "3D": "#8c5a2b",
                 "Action": "#6c3483", "Other": "#5d6b7a", "Theory / no data": "#8593a3"},
    "published": {"Conference": "#2f6fe0", "Workshop": "#f2872f", "Journal": "#1f9d61", "No venue found": "#8593a3"},
}
GROUPS = [("use", "Use"), ("modality", "Data type"), ("published", "Published")]
NO_DATA, OTHER, PAGE = "Theory / no data", "Other", "Paper page"


def author(name):
    parts = name.split(", ", 1)
    return " ".join(reversed(parts))


def links(p):
    pdf = f'<a href="{h(p["pdf"])}">PDF ↗</a>' if p["pdf"] else ""
    return f'<a href="{h(p["source"])}">{h(p["place"])} ↗</a>{pdf}'


def modality_label_order(papers):
    """Public modality labels by multi-label paper count (desc), then name."""
    counts = Counter(m for p in papers for m in p["modalities"])
    return sorted(counts, key=lambda name: (-counts[name], name))


def chart_group_order(papers, key="modality"):
    """Labels sorted by paper count (desc). Modality is multi-label; published is exclusive."""
    if key == "modality":
        return modality_label_order(papers)
    def group(p):
        return p["g"][key] if "g" in p else groups_of(p)[key]
    counts = Counter(group(p) for p in papers)
    return sorted(counts, key=lambda name: (-counts[name], name))


def primary_modality(modalities, rank):
    """Single color for a multi-label paper: its most common public form site-wide."""
    if not modalities:
        return NO_DATA
    return min(modalities, key=lambda m: (rank.get(m, 99), m))


def tags(p, modality_rank=None):
    """Boxed tags: venue, source, one Use, then settled Data types, then Action if it only conditions."""
    venue = p.get("venue")
    out = f'<span class="tag venue">{h(venue["label"])}</span>' if venue else ""
    out += (f'<a class="tag arxiv" href="https://arxiv.org/abs/{p["arxiv"]}">arXiv {p["arxiv"]}</a>' if p["arxiv"]
            else f'<a class="tag arxiv" href="{h(p["source"])}">{h(p["place"])}</a>' if p["place"] != PAGE or not venue else "")
    out += f'<span class="tag use" style="--c:{COLORS["use"][p["use"]]}">{h(p["use"])}</span>'
    rank = modality_rank or {}
    seen = set()
    primary = []
    for name in p.get("modalities") or []:
        if name in seen or name not in COLORS["modality"] or name == "Action":
            continue
        seen.add(name)
        primary.append(name)
    primary.sort(key=lambda name: (rank.get(name, 99), name))
    for name in primary:
        out += f'<span class="tag modality">{h(name)}</span>'
    # Action is a condition tag, not a chart modality. Keep it only when older detail still has it.
    if any(f.get("use") == "condition" and f.get("form") == "Action" for f in p.get("modality_detail") or []):
        out += '<span class="tag modality">Action-conditioned</span>'
    return f'<div class="tags">{out}</div>'


def card_questions(p):
    """Open questions that use this paper."""
    rows = "".join(f'<li><a href="index.html#{qid}">{h(short)}</a> <span>{h(side)}</span></li>'
                   for qid, short, side in p.get("open_questions", ()))
    return f'<section class="card-links card-questions"><h3>Open questions</h3><ul>{rows}</ul></section>' if rows else ""


def details(p):
    """Question and contributions for the 15 cleared cards; authors' abstract otherwise."""
    authors = ", ".join(author(a) for a in p["authors"])
    top = f"""<p class="authors">{h(authors)}</p>"""
    abstract = f"""<h3>Abstract</h3>
<p class="abstract">{h(p['abstract'])}</p>"""
    if p.get("question"):
        bullets = "".join(f"<li>{h(b)}</li>" for b in p["bullets"])
        return f"""<div class="detail">{top}
<h3>Key idea &amp; Contributions</h3>
<p class="idea">{h(p['question'])}</p>
<ul class="contributions">{bullets}</ul>
{abstract}{card_questions(p)}</div>"""
    return f"""<div class="detail">{top}
{abstract}{card_questions(p)}</div>"""


def paper_page(p):
    """Old paper URLs redirect into the catalogue; a noscript link still reaches the inline record."""
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<meta http-equiv="refresh" content="0;url=../papers.html?paper={p['id']}">
<title>{h(p['title'])} · {SITE}</title>
<link rel="canonical" href="../papers.html?paper={p['id']}">
</head><body>
<p><a href="../papers.html?paper={p['id']}">Open {h(p['title'])} in the catalogue</a></p>
</body></html>"""


def groups_of(p):
    return {"use": p["use"], "published": p["venue"]["kind"] if p["venue"] else p.get("where") or "No venue found"}


def payload(papers, guide, data):
    aliases = defaultdict(str)
    for item in guide:
        if item["kind"] == "alias":
            for pid in {s["paper"] for s in item["sources"]}:
                aliases[pid] += f' {item["text"]} {item["text"]}s'
    modality_rank = {name: i for i, name in enumerate(modality_label_order(papers))}
    rows = []
    for p in papers:
        note = details(p)
        if not p.get("question"):
            note = note.replace(h(p["abstract"]), "")
        # Dot color uses one primary form; legend/filters stay multi-label via modalities[].
        g = {"modality": primary_modality(p["modalities"], modality_rank), **groups_of(p)}
        rows.append({"id": p["id"], "at": f'arXiv {p["arxiv"]}' if p["arxiv"] else p["place"], "title": p["title"], "name": p.get("name", ""), "date": p["submitted"],
                     "g": g, "modalities": p["modalities"],
                     "modality_text": " ".join(f"{f.get('public_form') or f['form']} {f['use']}"
                                               for f in p.get("modality_detail", [])),
                     "venue": p["venue"]["label"] if p["venue"] else "",
                     "authors": ", ".join(author(a) for a in p["authors"]), "extra": aliases[p["id"]].strip(),
                     "question": p.get("question", ""), "bullets": p.get("bullets") or [],
                     "abstract": p["abstract"], "tags": tags(p, modality_rank),
                     "note": note, "links": links(p), "card": bool(p.get("question"))})
    return {"captured": data["captured"][:10], "colors": COLORS, "papers": rows}


def facet(key, label, values):
    choices = "".join(f'<label><input type="checkbox" value="{h(v)}">{h(v)}</label>' for v in values)
    return f"""<details class="facet" id="{key}" data-label="{label}"><summary>{label}</summary>
<div role="group" aria-label="{label}">{choices}</div></details>"""


def minis(papers):
    """Small monthly charts on one shared scale, one per use."""
    months = sorted({p["submitted"][:7] for p in papers})
    first, last = months[0], months[-1]
    span = (int(last[:4]) - int(first[:4])) * 12 + int(last[5:]) - int(first[5:]) + 1
    slot = lambda m: (int(m[:4]) - int(first[:4])) * 12 + int(m[5:]) - int(first[5:])
    shown = [m for m in COLORS["use"] if any(p["use"] == m for p in papers)]
    counts = {m: Counter(p["submitted"][:7] for p in papers if p["use"] == m) for m in shown}
    top = max(max(c.values(), default=0) for c in counts.values()) or 1
    out = ""
    for m in sorted(shown, key=lambda m: -sum(counts[m].values())):
        bars = "".join(f"M{slot(k)} 40h.8v-{n / top * 40:.2f}h-.8z" for k, n in sorted(counts[m].items()))
        out += f"""<button type="button" class="mini" data-use="{m}" style="--c:{COLORS['use'][m]}" aria-pressed="false">
<b>{m}</b> <span>{sum(counts[m].values())}</span><svg viewBox="0 0 {span} 40" preserveAspectRatio="none" aria-hidden="true"><path d="{bars}"/></svg></button>"""
    return out


def paper_count(q):
    return f'{len(q["evidence"])} papers across {len({i["side"] for i in q["evidence"]})} sides'


def home_questions(questions):
    if not questions:
        body = "<p>No open questions have cleared review yet.</p>"
    else:
        rows = "".join(
            f'<li><a href="index.html#{q["id"]}">{h(q["question"])}</a>'
            f'<span class="fine">{paper_count(q)}</span></li>' for q in questions)
        body = f'<ul class="qstrip">{rows}</ul>'
    return f"""<section id="open-questions" aria-labelledby="open-questions-title">
<div class="section-head"><h2 id="open-questions-title">Where papers disagree</h2></div>
{body}</section>"""


def papers_page(every, data, questions=()):
    """The public catalogue. Self-posted archive papers are not included."""
    if not every:
        return shell("Papers", "<h1>JEPA papers</h1><p>No papers have cleared screening yet.</p>", page="papers")
    papers = list(every)
    latest = max(p["submitted"] for p in papers)
    year = latest[:4]
    recent = sum(p["submitted"].startswith(year) for p in papers)
    values = lambda key: chart_group_order(papers, key)
    # Same multi-label set and size order as the main-plot legend.
    modalities = [m for m in modality_label_order(every) if m in COLORS["modality"] and m != "Action"]
    tabs = "".join(f'<button type="button" data-group="{k}" aria-pressed="false">{label}</button>' for k, label in GROUPS)
    months = Counter(p["submitted"][:7] for p in papers)
    rows = "".join(f'<tr><th scope="row">{m}</th><td>{n}</td></tr>' for m, n in sorted(months.items(), reverse=True))
    plain = "".join(
        f'<li id="p-{p["id"]}"><a href="?paper={p["id"]}">{h(p["title"])}</a>'
        + (f'<p>{h(p["question"])}</p>' if p.get("question") else "")
        + '</li>' for p in papers)
    return shell("JEPA papers", f"""<section id="boom" aria-labelledby="headline">
<div class="tools enhanced"><div class="tabs" role="group" aria-label="Group papers by"><span>Group by</span>{tabs}</div>
<button type="button" id="replay">Replay ↻</button></div>
<div class="stage"><div class="headline"><h1 id="headline"><span id="total">{len(papers)}</span> JEPA papers</h1>
<p id="story">{recent} of them, {recent / len(papers):.0%}, appeared in {year}.</p></div>
<div id="plot" class="enhanced"><canvas id="dots" role="img" aria-label="Papers per month, one dot per paper. The table below has the same numbers."></canvas><div id="tip" hidden></div></div>
<div id="months" class="enhanced" role="toolbar" aria-label="Filter by month. Use the arrow keys to move."></div>
<div id="years" class="enhanced" aria-hidden="true"></div></div>
<div id="legend" class="enhanced" role="group" aria-label="Filter by group"></div>
<p class="fine caption">Each dot is one paper, placed by the month it first appeared. Found on arXiv, Semantic Scholar and OpenAlex; searched {when(data["searched"])}, so {date.fromisoformat(latest).strftime("%B")} is incomplete. <a href="methods.html">How papers are counted</a></p>
<details id="numbers"><summary>Show the numbers as a table</summary><div class="table" tabindex="0" role="region" aria-label="Papers per month"><table>
<thead><tr><th scope="col">Month</th><th scope="col">Papers</th></tr></thead><tbody>{rows}</tbody></table></div></details></section>
{home_questions(questions)}
<section id="papers" tabindex="-1" aria-labelledby="catalogue">
<div class="discovery enhanced" id="discovery">
<label class="search"><svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><circle cx="8" cy="8" r="6"/><path d="m13 13 5 5"/></svg>
<input type="search" aria-label="Search papers" placeholder="Search titles, questions, abstracts, authors, venues or arXiv IDs" id="q"></label>
<div class="facets">{facet("use", "Use", values("use"))}{facet("modality", "Data type", modalities)}{facet("published", "Published", chart_group_order(every, "published"))}{facet("year", "Year", sorted({p["submitted"][:4] for p in papers}, reverse=True))}</div>
<div class="minis" role="group" aria-label="Papers per month by use, on one shared scale. Select one to filter.">{minis(papers)}</div>
</div>
<div class="section-head"><h2 id="catalogue">Papers <span id="count" aria-live="polite">{len(papers)}</span></h2>
<div id="active" hidden><span></span><button type="button" id="clear">Clear filters ×</button></div></div>
<p id="empty" hidden role="status">No matching papers. Try a different term or clear the filters.</p>
<div id="since" hidden></div>
<ul id="list"></ul><button type="button" id="more" class="enhanced" hidden>Show more papers</button>
<noscript><ul class="plain">{plain}</ul></noscript></section>""", page="papers",
                 scripts='<script src="assets/papers.js"></script><script src="assets/app.js"></script>')
