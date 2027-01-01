"""The front page: a viral claim, "I've completely solved JEPA", answered with "Solved what?"

The two posts and the short answers live in claim.json, tied to an independent check.
The papers behind each problem come from settled measured results. Front papers and short answers need an independent check.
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
from layout import ISSUES, SINCE, shell, when
from plain_text import clean_quote

CLAIM = ROOT / "claim.json"
# Plain-language help for the open questions.
TERMS = [
    ("Collapse", "The encoder gives nearly the same embedding to every input, or uses only a few dimensions, so the embedding says little about the input."),
    ("SIGReg", "A training term that pushes embeddings toward a bell-shaped distribution spread equally in every direction, to prevent collapse."),
    ("EMA teacher", "A second encoder that supplies the prediction targets. Its weights are a slowly moving average of the main encoder’s weights."),
    ("Stop-gradient", "Training does not update the model through the target side of the loss."),
    ("Probe", "A small model trained on frozen embeddings to test what information can be read from them. A linear probe is the simplest kind."),
    ("Rollout", "Predicting several steps ahead by feeding each prediction back in as the next input."),
    ("Closed-loop success", "How often an agent finishes the task when it acts, observes the result and continues."),
    ("LeWM", "LeWorldModel, a small JEPA world model trained from pixels and used as the baseline in many planning papers."),
    ("Push-T, OGBench-Cube, TwoRoom, Reacher", "Simulated control tasks: pushing a T-shaped block, moving cubes with a robot arm, navigating between two rooms, and reaching a target with a two-joint arm."),
    ("IntPhys and IntPhys 2", "Tests that compare physically possible and impossible videos. Guessing gives 50% when videos are compared in pairs."),
    ("Spearman correlation", "How well two rankings agree, from −1 (opposite) through 0 (no monotonic relation) to 1 (same order)."),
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


def post(name, p, lines, counts=None):
    """One post in our own frame, laid out like X's. Nothing is loaded from X, and the count comes from views.json."""
    got = (counts or {}).get(p["id"], {})
    d = date.fromisoformat(p["date"])
    read = f' title="Counted {when(got["read"])}"' if got else ""
    views = f' · <span class="views"{read}><b>{short_count(got["views"])}</b> Views</span>' if got else ""
    likes = f'<span class="likes">{HEART}<span class="sr">Likes: </span>{short_count(got["likes"])}</span>' if got.get("likes") else ""
    initials = "".join(word[0] for word in p["author"].split())
    return f"""<article class="post" id="{name}" aria-label="Post by {h(p['author'])} on X">
<div class="by"><span class="face" aria-hidden="true">{h(initials)}</span><p><b>{h(p['author'])}</b><span>@{h(p['url'].split('/')[3])}</span></p>{X_MARK}</div>
<blockquote cite="{h(p['url'])}"><p>{"<br>".join(map(h, lines))}</p></blockquote>
<p class="sent"><time datetime="{p['date']}">{d:%b} {d.day}, {d.year}</time>{views}</p>
<p class="acts">{likes}<a href="{h(p['url'])}">Read on X ↗</a></p></article>"""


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


def problem(item, q, papers_by_id):
    """One problem: its question, a plain answer, and the front papers on each side."""
    lanes = ""
    for side in q["sides"]:
        got = [e for e in q["evidence"] if e["side"] == side["id"] and e.get("front")]
        if not got:
            got = [e for e in q["evidence"] if e["side"] == side["id"]][:3]
        dots = "".join(
            f'<li><a class="fall" href="#ev-{q["id"]}-{e["paper"]}" data-title="{h(papers_by_id[e["paper"]]["title"])}" '
            f'data-finding="{h(e["finding"])}" aria-label="{h(papers_by_id[e["paper"]]["title"])}"></a></li>' for e in got)
        lanes += f'<div class="side-of"><ol>{dots}</ol><p>{h(side["label"])}</p></div>'
    n = len(q["evidence"])
    return f"""<article class="picked" id="pick-{q['id']}" aria-labelledby="ask-{q['id']}">
<h3 id="ask-{q['id']}">{h(item['ask'])}</h3>
<p class="answer"><b>Still open.</b> {h(item['answer'])}</p>
<div class="sides">{lanes}</div>
<p class="paper-note" aria-live="polite">Each dot is a paper. More dots is not a vote.</p>
<p><a class="deeper btn main" href="#{q['id']}">Read all {n} findings →</a></p></article>"""


def evidence(item, papers_by_id, clean):
    pid = item["paper"]
    href, label = source_link(pid, item, papers_by_id)
    return f"""<li id="ev-{{qid}}-{pid}"><details class="ev"><summary><b>{h(papers_by_id[pid]["title"])}</b><span>{h(item["finding"])}</span></summary>
<p><b>Setting:</b> {h(item["setting"])}</p>
<blockquote>{h(clean(item["quote"]))}</blockquote>
<p class="fine"><a href="{h(href)}">{h(label)} ↗</a> {h(item["section"])} · <a href="papers.html?paper={pid}">In Papers</a></p></details></li>"""


def debate(q, papers_by_id, clean, issues):
    lanes = ""
    for side in q["sides"]:
        items = [i for i in q["evidence"] if i["side"] == side["id"]]
        lane = f'{q["id"]}-{side["id"]}'
        dots = "".join(
            f'<li><button type="button" class="dot" data-show="ev-{q["id"]}-{i["paper"]}" '
            f'aria-label="{h(papers_by_id[i["paper"]]["title"])}"></button></li>' for i in items)
        rows = "".join(evidence(i, papers_by_id, clean).replace("{qid}", q["id"]) for i in items)
        body = f'<ul class="lane-papers" id="lane-{lane}">{rows}</ul>' if rows else '<p class="fine">Nothing on this side has cleared review yet.</p>'
        lanes += f"""<section class="lane" data-side="{h(side["id"])}">
<ol class="dots enhanced">{dots}</ol>
<h3><button type="button" class="lane-name" aria-expanded="true" aria-controls="lane-{lane}">{h(side["label"])}</button></h3>
{body}</section>"""
    issue = issues + "?" + urlencode({
        "title": f'Open question: {q["short"]}',
        "body": f'Question: {q["question"]}\n\nPaper (arXiv ID):\n\nWhat it shows, with the relevant passage:\n',
    }, quote_via=quote)
    return f"""<article class="debate" id="{q['id']}" tabindex="-1" aria-labelledby="{q['id']}-title">
<p class="enhanced"><a class="back btn" href="#problems">← All problems</a></p>
<h2 id="{q['id']}-title">{h(q['question'])}</h2>
<p class="fine">Each dot is a paper. More dots is not a vote.</p>
<div class="lanes">{lanes}</div>
<details class="more"><summary>Where this stands, and what would settle it</summary>
<p>{h(q['why'])}</p><p>{h(q['standing'])}</p><p><b>What would settle it:</b> {h(q['settle'])}</p>
<p class="fine"><a href="{h(issue)}">Something missing? ↗</a></p></details>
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
<p class="fine">One real experiment. Guess the result, then see the number, the quote and the paper. The draw is random. The facts are not.</p>
<article id="guess-card" hidden>
<p class="fine" id="guess-problem"></p>
<p id="guess-setup"></p>
<p id="guess-ask"><b></b></p>
<div id="guess-choices" role="group" aria-labelledby="guess-ask"></div>
<div id="guess-reveal" hidden>
<p id="guess-verdict" role="status"></p>
<p id="guess-result"></p>
<p class="fine" id="guess-caveat"></p>
<blockquote id="guess-quote"></blockquote>
<p class="fine" id="guess-source"></p>
<p><button type="button" class="btn main" id="guess-next">Try another</button> <a id="guess-share" href="index.html">Link to this card</a></p>
</div></article>
<p class="fine guess-links">{links}</p>
<script type="application/json" id="guess-data">{data}</script>
</div></section>"""


def body(claim, questions, papers_by_id, clean, issues, terms, news=(), deck=(), views=None, visit=""):
    by_id = {q["id"]: q for q in questions}
    shown = [(p, by_id[p["id"]]) for p in claim["problems"] if p["id"] in by_id]
    more = [q for q in questions if q["id"] not in {p["id"] for p in claim["problems"]}]
    words = "".join(f'<button type="button" class="word" data-pick="{p["id"]}" aria-pressed="{str(not i).lower()}" '
                    f'aria-controls="pick-{p["id"]}">{h(p["word"])}?</button>' for i, (p, _) in enumerate(shown))
    answers = "".join(problem(p, q, papers_by_id) for p, q in shown)
    more = '<p class="also">Also disputed: ' + "".join(f'<a href="#{q["id"]}">{h(q["short"])}</a>' for q in more) + "</p>" if more else ""
    problems = f"""<section id="problems" tabindex="-1" aria-labelledby="problems-title"><div class="wide">
<h2 id="problems-title">Pick a problem</h2>
<div class="pick"><div class="words enhanced" role="group" aria-labelledby="problems-title">{words}</div>
<div class="views">{answers}</div></div>{more}</div></section>""" if shown else ""
    debates = "".join(debate(q, papers_by_id, clean, issues) for q in questions)
    glossary = "".join(f"<div><dt>{h(name)}</dt><dd>{h(text)}</dd></div>" for name, text in terms)
    debates = f"""<section id="debates" aria-label="Where papers disagree"><div class="wide">{debates}
<details class="more" id="terms"><summary>Words used here</summary><dl class="facts">{glossary}</dl></details></div></section>""" if debates else ""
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
</div>
{debates}"""


def page(claim, questions, papers_by_id, news=(), deck=None, views=None, visit=""):
    # Paper links from older homepages still arrive here, so they are sent on to the catalogue.
    redirect = """<script>
if (new URLSearchParams(location.search).has("paper")) location.replace("papers.html" + location.search + location.hash);
</script>"""
    deck = guesses.cards() if deck is None else deck
    return shell(claim["headline"], body(claim, questions, papers_by_id, clean_quote, ISSUES, TERMS, news, deck, views, visit), page="index",
                 description="Someone says he has completely solved JEPA. Solved what?", theme="front",
                 head=redirect + '<link rel="stylesheet" href="assets/front.css">', scripts='<script src="assets/front.js"></script>')
