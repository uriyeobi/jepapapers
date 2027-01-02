"""What every page shares: the header, the footer and a few words about the site."""
import json
from collections import Counter
from datetime import date
from html import escape as h

NAV_PAGES = (
    ("index", "Home"),
    ("papers", "Papers"),
    ("news", "Latest"),
)
SITE = "JEPA and Beyond"
ISSUES = "https://github.com/uriyeobi/jepaandbeyond/issues/new"
ADDRESS = "https://jepaandbeyond.com/"
CREDIT = "Read and labelled by AI"
TAGLINE = "What JEPA papers found, and where they disagree."


FEEDS = {"feed.xml": "Latest", "papers.xml": "New papers"}
FOLLOW_SCRIPT = '<script src="assets/follow.js"></script>'
FEED_ICON = ('<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true">'
             '<path d="M2.5 2.5a11 11 0 0 1 11 11M2.5 7.5a6 6 0 0 1 6 6"/><circle cx="3" cy="13" r="1.5" fill="currentColor" stroke="none"/></svg>')


def follow(file):
    """The Follow button beside a page title. assets/follow.js opens the panel; without it the link opens the feed."""
    return f"""<div class="follow"><a class="btn" href="{file}">{FEED_ICON}Follow</a>
<div id="follow-panel" role="group" aria-label="{FEEDS[file]} feed" hidden>
<p>Paste this into a feed reader, or into Slack or Discord, to see new items as they appear.</p>
<div class="copy"><code><span>{ADDRESS}<wbr>{file}</span></code><button type="button" class="btn">Copy</button></div>
<p role="status" class="sr"></p><a href="{file}">Open the feed file</a></div></div>"""


def visit_script(news, papers):
    """When the items on the site went live, counted per moment. assets/visit.js compares them in the browser."""
    stamp = lambda s: s if len(s) > 10 else s + "T00:00:00Z"
    a, b = Counter(map(stamp, news)), Counter(map(stamp, papers))
    data = {"newest": max([*a, *b], default="2000-01-01T00:00:00Z"), "news": a, "papers": b}
    return f'<script src="assets/visit.js" data-visit="{h(json.dumps(data, separators=(",", ":")))}"></script>'


SINCE = '<p id="since" class="since" hidden></p>'


def when(iso):
    return date.fromisoformat(iso).strftime("%d %b %Y").lstrip("0")


def shell(title, body, prefix="", page="", scripts="", description="", head="", theme="", listed=True):
    home = prefix + "index.html"
    nav = "".join(
        f'<a href="{prefix}{name}.html"{" aria-current=page" if name == page else ""}>{label}</a>'
        for name, label in NAV_PAGES)
    desc = (description or TAGLINE).rstrip(".")
    desc += "" if desc.endswith("?") else "."
    address = ADDRESS + ("" if page == "index" else f"{page or 'methods'}.html")
    found = (f'<link rel="canonical" href="{address}">\n<meta property="og:url" content="{address}">' if listed
             else '<meta name="robots" content="noindex">')
    feeds = "".join(f'<link rel="alternate" type="application/atom+xml" title="{SITE}: {name}" href="{prefix}{file}">' for file, name in FEEDS.items())
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="referrer" content="no-referrer">
{found}
<title>{h(SITE)}</title>
<meta name="description" content="{h(desc)}">
<meta property="og:type" content="website"><meta property="og:site_name" content="{SITE}"><meta property="og:title" content="{h(title)}"><meta property="og:description" content="{h(desc)}">
<meta property="og:image" content="{ADDRESS}assets/share.png"><meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{h(title)}"><meta name="twitter:description" content="{h(desc)}"><meta name="twitter:image" content="{ADDRESS}assets/share.png">
<link rel="icon" href="{prefix}assets/icon.svg">
{feeds}
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&amp;family=IBM+Plex+Sans:wght@400;500;600&amp;family=Source+Serif+4:opsz,wght@8..60,500;8..60,600&amp;display=swap" rel="stylesheet">
<link rel="stylesheet" href="{prefix}assets/styles.css">{head}
</head><body{f' class="{theme}"' if theme else ""}>
<a class="skip" href="#main">Skip to content</a>
<header><div class="wrap mast">
<a class="brand" href="{home}"><img src="{prefix}assets/icon.svg" width="36" height="36" alt=""><span>{SITE}<small>{TAGLINE}</small></span></a>
<nav aria-label="Primary">{nav}</nav></div></header>
<main id="main" class="wrap">{body}</main>
<footer class="wrap">{SITE} <span>{CREDIT} · <a href="{prefix}methods.html">How this was made</a></span></footer>
{scripts}
</body></html>"""


def lost_page():
    """GitHub Pages shows this for any missing address, at any depth, so its links start from the site's root."""
    root = "/" + ADDRESS.split("/", 3)[3]
    return shell("Masked", f"""<article id="lost"><h1>This page is masked.</h1>
<p>Try predicting it from context, or go to <a href="{root}index.html">Home</a>, <a href="{root}papers.html">Papers</a> or <a href="{root}news.html">Latest</a>.</p></article>""",
                 prefix=root, page="404", description="This page is masked. Try predicting it from context", listed=False)


def moved_page():
    """The Playground was taken down on 29 December 2026. Its old address opens the front page."""
    return f"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow">
<meta http-equiv="refresh" content="0;url=index.html">
<title>{SITE}</title>
</head><body>
<p><a href="index.html">Open {SITE}</a></p>
</body></html>"""
