"""The front page: a viral claim, "I've completely solved JEPA", answered with "Solved what?"

The two posts live in claim.json, tied to an independent check.
The papers behind each problem come from settled measured results. The one sentence on each problem lives in questions.json. Held front papers stay off. A held sentence is omitted; the problem still shows.
"""
import hashlib
import json
from datetime import date
from html import escape as h
from urllib.parse import quote, urlencode

from evidence import ROOT, read
import guesses
import news_page
import theme
from layout import ISSUES, SITE, SINCE, shell, when
from plain_text import clean_quote

CLAIM = ROOT / "claim.json"
POINT = "Point at a dot to preview its paper. Click to open it."
# Plain-language help for the open questions.
TERMS = [
    ("Collapse", "The encoder gives nearly the same embedding to every input, or uses only a few dimensions, so the embedding says little about the input."),
    ("Embedding", "The vector a model produces for an input. A JEPA predicts embeddings rather than the input itself."),
    ("SIGReg", "A loss term that spreads embeddings toward an even, bell-shaped distribution, used to prevent collapse."),
    ("EMA teacher", "A second encoder that supplies the prediction targets. Its weights are a slowly moving average of the main encoder’s weights."),
    ("Stop-gradient", "Gradients from the loss do not flow back through the target. The target encoder may still be updated as a moving average."),
    ("Probe", "A small model trained on frozen embeddings to test what can be read from them. A linear probe is the simplest kind."),
    ("Rollout", "Predicting several steps ahead by feeding each prediction back in as the next input."),
    ("Closed-loop success", "How often an agent finishes the task when it acts, observes the result and continues."),
    ("LeWM", "LeWorldModel, a small JEPA world model trained from pixels and used as a baseline in many planning papers."),
    ("Push-T, OGBench-Cube, TwoRoom, Reacher", "Simulated control tasks: pushing a T-shaped block, moving cubes with a robot arm, navigating between two rooms, and reaching a target with a two-joint arm."),
    ("Spearman correlation", "How closely two rankings agree, from −1 for the reverse order, through 0 for no consistent order, to 1 for the same order."),
    ("Gains shrink", "The last gain is less than half the average earlier gain. When every level is a number, gains are compared per doubling."),
    ("Add-on", "Printed before some findings. In the reading rules it means a JEPA loss or module added to another model, compared with that model without it. Some printed labels do not match that rule."),
    ("LLM", "A large language model, trained to predict text."),
    ("VLM", "A vision-language model, which takes images and text."),
    ("VLA", "A vision-language-action model, which takes images and language and produces actions."),
]


def revision(claim):
    """Changes whenever a quote or short answer does, so an old check can't cover new words."""
    checked = {k: v for k, v in claim.items() if k not in ("headline", "review")}
    return hashlib.sha256(json.dumps(checked, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def load():
    claim = read(CLAIM)
    if claim.get("review", {}).get("revision") != revision(claim):
        raise ValueError(f"claim.json changed since its last independent check (now {revision(claim)})")
    return claim


X_MARK = '<svg class="x-mark" viewBox="0 0 24 24" aria-hidden="true"><path d="M18.2 2.3h3.4l-7.4 8.4L23 21.8h-6.8l-5.3-7-6.1 7H1.4l7.9-9L1 2.3h7l4.8 6.4zm-1.2 17.5h1.9L7 4.2H5z" fill="currentColor"/></svg>'
HEART = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21C5 15.4 2 12 2 8.1A5.1 5.1 0 0 1 7.1 3c2 0 3.8 1.1 4.9 2.9C13.1 4.1 14.9 3 16.9 3A5.1 5.1 0 0 1 22 8.1C22 12 19 15.4 12 21z" fill="' + theme.EXCEPTIONS["heart"] + '"/></svg>'


def short_count(n):
    """The way X writes a count: 12.9M, 36.3K, 788K. It cuts extra digits instead of rounding up."""
    for size, unit in ((1_000_000, "M"), (1_000, "K")):
        if n >= size:
            tenths = n * 10 // size
            return (f"{tenths // 10}" if tenths >= 1000 or tenths % 10 == 0 else f"{tenths // 10}.{tenths % 10}") + unit
    return str(n)


REPLY = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5.5h16v10.2H9.2L4 19.5z" fill="none" stroke="currentColor" stroke-width="1.7"/></svg>'
REPOST = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 7h9.5l-2-2M17 17H7.5l2 2M16.5 7v4.5M7.5 17v-4.5" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"/></svg>'
SAVE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5h10v15l-5-3.2-5 3.2z" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round"/></svg>'


def post(name, p, lines, counts=None):
    """One post in our own frame, laid out like X's. Nothing is loaded from X, and the counts come from views.json."""
    got = (counts or {}).get(p["id"], {})
    d = date.fromisoformat(p["date"])
    read = f' title="Counted {when(got["read"])}"' if got else ""
    views = f' · <span class="views"{read}><b>{short_count(got["views"])}</b> Views</span>' if got else ""
    initials = "".join(word[0] for word in p["author"].split())
    face = ROOT / "pictures" / f'avatar-{p["id"]}.jpg'
    mark = (f'<img class="face" src="pictures/avatar-{h(p["id"])}.jpg" width="46" height="46" alt="">'
            if face.exists() else f'<span class="face" aria-hidden="true">{h(initials)}</span>')
    def count(icon, label, key):
        if key not in got:
            return ""
        return f'<span class="act">{icon}<span class="sr">{label}: </span>{short_count(got[key])}</span>'
    acts = "".join((count(REPLY, "Replies", "replies"), count(REPOST, "Reposts", "reposts"),
                    count(HEART, "Likes", "likes"), count(SAVE, "Bookmarks", "bookmarks")))
    return f"""<article class="post" id="{name}" aria-label="Post by {h(p['author'])} on X">
<div class="by">{mark}<p><b>{h(p['author'])}</b><span>@{h(p['url'].split('/')[3])}</span></p>{X_MARK}</div>
<blockquote cite="{h(p['url'])}"><p>{"<br>".join(map(h, lines))}</p></blockquote>
<p class="sent"><time datetime="{p['date']}">{d:%b} {d.day}, {d.year}</time>{views}</p>
<p class="acts">{acts}<a href="{h(p['url'])}">Read on X ↗</a></p></article>"""


def source_link(pid, item, papers_by_id):
    """Public source for a paper: arXiv when we have it, otherwise the stored paper link."""
    paper = papers_by_id.get(pid, {})
    version = item.get("version") or paper.get("version") or ""
    arxiv = paper.get("arxiv") or (pid if pid[:1].isdigit() else "")
    if arxiv:
        href = f'https://arxiv.org/abs/{arxiv}v{version}' if version else f'https://arxiv.org/abs/{arxiv}'
        label = f'arXiv {arxiv}v{version}' if version else f'arXiv {arxiv}'
        return href, label
    href = paper.get("source") or f'papers.html?paper={pid}'
    return href, paper.get("place") or "Source"


def evidence(item, papers_by_id, clean):
    pid = item["paper"]
    href, label = source_link(pid, item, papers_by_id)
    return f"""<li id="ev-{{qid}}-{pid}"><details class="ev"><summary><b>{h(papers_by_id[pid]["title"])}</b><span>{h(item["finding"])}</span></summary>
<p><b>Setting:</b> {h(item["setting"])}</p>
<blockquote>{h(item.get("shown") or clean(item["quote"]))}</blockquote>
<p class="fine"><a href="{h(href)}">{h(label)} ↗</a> {h(item["section"])} · <a href="papers.html?paper={pid}">In Papers</a></p></details></li>"""


def debate(q, papers_by_id, clean):
    """One problem in full: the rule sentence, then every paper on each side."""
    lanes = ""
    for side in q["sides"]:
        items = [i for i in q["evidence"] if i["side"] == side["id"]]
        lane = f'lane-{q["id"]}-{side["id"]}'
        dots = "".join(
            f'<li><button type="button" class="dot" data-show="ev-{q["id"]}-{i["paper"]}" '
            f'data-title="{h(papers_by_id[i["paper"]]["title"])}" data-finding="{h(i["finding"])}" '
            f'aria-label="{h(papers_by_id[i["paper"]]["title"])}"></button></li>' for i in items)
        rows = "".join(evidence(i, papers_by_id, clean).replace("{qid}", q["id"]) for i in items)
        n = len(items)
        # One paper is already the whole side, so only a longer side needs a full-list button.
        button = (f'<p class="lane-tools enhanced"><button type="button" class="btn show-all" aria-expanded="false" '
                  f'aria-controls="{lane}" data-all="Show all {n} papers">Show all {n} papers</button></p>') if n > 1 else ""
        papers = (f'{button}<ol class="dots enhanced">{dots}</ol><ul class="lane-papers" id="{lane}">{rows}</ul>' if n
                  else '<p class="fine">Nothing on this side has cleared review yet.</p>')
        # A long side beside two others gets more width, so its dots and the preview fit on one screen.
        lanes += f"""<section class="lane{" long" if n > 60 and len(q["sides"]) > 2 else ""}" data-side="{h(side["id"])}">
<h4 class="lane-name">{h(side["label"])}</h4>
{papers}</section>"""
    answer = f'<p class="answer">{h(q["answer"])}</p>' if q.get("answer") else ""
    return f"""<article class="debate" id="{q['id']}" tabindex="-1" aria-labelledby="{q['id']}-title">
<h3 id="{q['id']}-title">{h(q['question'])}</h3>
{answer}
<div class="lanes">{lanes}</div>
<div class="finding enhanced"><p class="peek">{POINT}</p><div class="opened" tabindex="-1" hidden></div></div>
</article>"""


def guess_game(deck, papers_by_id):
    """The game markup. Hidden until JavaScript runs; without it the problems stay."""
    if not deck:
        return ""
    payload = []
    for card in deck:
        paper = papers_by_id.get(card["paper"], {})
        version = paper.get("version") or ""
        payload.append({**card, "title": paper.get("title", card["paper"]),
                        "href": f'https://arxiv.org/abs/{card["paper"]}v{version}' if version else f'https://arxiv.org/abs/{card["paper"]}',
                        "papers": f'papers.html?paper={card["paper"]}'})
    data = json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
    links = "".join(f'<a href="index.html?card={h(c["id"])}">{h(c["id"])}</a>' for c in deck)
    return f"""<section id="guess" class="enhanced" tabindex="-1" aria-labelledby="guess-title"><div class="wide">
<h2 id="guess-title">Guess, then see the paper</h2>
<article id="guess-card" hidden>
<p class="fine" id="guess-problem"></p>
<p id="guess-setup"><span id="guess-setup-text"></span> <b id="guess-ask"></b></p>
<div id="guess-choices" role="group" aria-labelledby="guess-ask"></div>
<div id="guess-reveal" hidden>
<p id="guess-answer" role="status"><b id="guess-verdict"></b> <span id="guess-result"></span></p>
<p class="fine" id="guess-caveat"></p>
<details id="guess-quote"><summary>Quote from the paper</summary><blockquote></blockquote></details>
<p id="guess-actions"><span class="fine" id="guess-source"></span> <button type="button" class="btn main" id="guess-next">Try another</button> <a id="guess-share" href="index.html">Link to this card</a></p>
</div></article>
<p class="fine guess-links">{links}</p>
<script type="application/json" id="guess-data">{data}</script>
</div></section>"""


def body(claim, questions, papers_by_id, clean, issues, terms, news=(), deck=(), views=None, visit=""):
    by_id = {q["id"]: q for q in questions}
    said = {p["id"]: p for p in claim["problems"]}
    # Problems named on this page come first; any newer question joins the end of the list.
    # The list itself is ordered by how many papers each problem shows. A tie keeps that earlier order.
    shown = [by_id[pid] for pid in said if pid in by_id] + [q for q in questions if q["id"] not in said]
    shown.sort(key=lambda q: -len(q["evidence"]))
    words = "".join(f'<button type="button" class="word" data-pick="{q["id"]}" aria-pressed="{str(not i).lower()}" '
                    f'aria-controls="{q["id"]}">{h(said.get(q["id"], {}).get("word", q["short"]))}</button>'
                    for i, q in enumerate(shown))
    answers = "".join(debate(q, papers_by_id, clean) for q in shown)
    glossary = "".join(f"<div><dt>{h(name)}</dt><dd>{h(text)}</dd></div>" for name, text in terms)
    issue = issues + "?" + urlencode({
        "title": "Open question: a missing paper",
        "body": "Question:\n\nPaper (arXiv ID):\n\nWhat it shows, with the relevant passage:\n",
    }, quote_via=quote)
    problems = f"""<section id="problems" tabindex="-1" aria-labelledby="problems-title"><div class="wide">
<h2 id="problems-title">Pick a problem</h2>
<div class="pick"><div class="words enhanced" role="group" aria-labelledby="problems-title">{words}</div>
<div class="views">{answers}
<details class="more" id="terms"><summary>Words used here</summary><dl class="facts">{glossary}</dl></details>
<p class="fine missing"><a href="{h(issue)}">Something missing? ↗</a></p></div></div></div></section>""" if shown else ""
    return f"""<div id="front">
<section id="claim" aria-labelledby="claim-title"><div class="wide">
{SINCE + visit if visit else ""}<div class="posts">{post("post", claim["post"], claim["post"]["lines"], views)}
{post("reply", claim["reply"], [claim["reply"]["text"]], views)}</div>
<h1 id="claim-title">{h(claim['headline']).replace(' ', '<br class="narrow"> ')}</h1>
</div></section>
{problems}
{guess_game(deck, papers_by_id)}
{news_page.strip(news)}
<section id="next" aria-label="Where to go next"><div class="wide">
<a class="go" href="papers.html"><b>Search {len(papers_by_id):,} papers</b><span>Everything we found on JEPA</span></a>
<a class="go" href="news.html"><b>Latest</b><span>What people are saying about JEPA</span></a>
</div></section>
</div>"""


def page(claim, questions, papers_by_id, news=(), deck=None, views=None, visit=""):
    # Paper links from older homepages still arrive here, so they are sent on to the catalogue.
    redirect = """<script>
if (new URLSearchParams(location.search).has("paper")) location.replace("papers.html" + location.search + location.hash);
</script>"""
    deck = guesses.cards() if deck is None else deck
    return shell(SITE, body(claim, questions, papers_by_id, clean_quote, ISSUES, TERMS, news, deck, views, visit), page="index",
                 description="Someone says he has completely solved JEPA. Solved what?", theme="front",
                 head=redirect + '<link rel="stylesheet" href="assets/front.css">', scripts='<script src="assets/front.js"></script>')
