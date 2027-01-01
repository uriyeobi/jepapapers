"""The Latest page and the short strip on the front page. Both show only items the owner approved.

The file and its address keep the old name, news.html, so existing links work.
"""
from datetime import date, timedelta
from html import escape as h

import theme
from evidence import ROOT
from layout import FOLLOW_SCRIPT, follow, shell, when

# One mark per kind of source, so a video, a post and an article can be told apart at a glance.
MARKS = {
    "video": '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="2" y="5" width="20" height="14" rx="4" fill="{youtube}"/><path d="M10 9.2v5.6L15.2 12z" fill="{mark-white}"/></svg>',
    "post": '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="2" y="2" width="20" height="20" rx="5" fill="{x}"/><path d="M7 7.5h2.3l2.4 3.3 2.7-3.3H17l-3.7 4.4L17.2 16.5h-2.3l-2.6-3.6-3 3.6H6.8l4-4.7z" fill="{mark-white}"/></svg>',
    "paper": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 3h7l5 5v13H7z" class="ground" stroke="currentColor" stroke-width="1.4"/><path d="M14 3v5h5" fill="none" stroke="currentColor" stroke-width="1.4"/><path d="M9.5 12h7M9.5 15.5h7" stroke="currentColor" stroke-width="1.3"/></svg>',
    "project": '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9" class="ground" stroke="currentColor" stroke-width="1.4"/><path d="M3.5 12h17M12 3.5c2.4 2.6 3.6 5.4 3.6 8.5S14.4 17.9 12 20.5C9.6 17.9 8.4 15.1 8.4 12S9.6 6.1 12 3.5z" fill="none" stroke="currentColor" stroke-width="1.3"/></svg>',
    "news": '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2" class="ground" stroke="currentColor" stroke-width="1.4"/><path d="M6.5 9h7M6.5 12h11M6.5 15h9" stroke="currentColor" stroke-width="1.3"/></svg>',
    "article": '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="3" width="14" height="18" rx="2" class="ground" stroke="currentColor" stroke-width="1.4"/><path d="M8.5 8h7M8.5 11.5h7M8.5 15h5" stroke="currentColor" stroke-width="1.3"/></svg>',
}
MARKS = {k: v.format(**theme.EXCEPTIONS) for k, v in MARKS.items()}
NEWS = {"thestar.com.my"}


def kind(item):
    if item["source"] == "YouTube":
        return "video"
    if item["source"] == "X":
        return "post"
    if item["url"].lower().endswith(".pdf"):
        return "paper"
    if item["source"].endswith("github.io") or item["source"] in ("GitHub", "GitLab", "Hugging Face"):
        return "project"
    if item["source"] in NEWS:
        return "news"
    return "article"


def has_picture(item):
    """Videos and projects show their own picture. Articles, news and posts keep an icon only."""
    return kind(item) in ("video", "project")


def picture(item):
    path = ROOT / "pictures" / f'{item["id"]}.jpg'
    return f'pictures/{item["id"]}.jpg' if has_picture(item) and path.exists() else ""


def row(i):
    talk = f' · <a href="{h(i["discussion"])}">Discussion ↗</a>' if i["discussion"] and i["discussion"] != i["url"] else ""
    shot = picture(i)
    image = f'<a class="shot" href="{h(i["url"])}" tabindex="-1" aria-hidden="true"><img src="{h(shot)}" alt="" loading="lazy"></a>' if shot else ""
    shown = f' data-shown="{h(i["shown"])}"' if i.get("shown") else ""
    return f"""<li class="story"{shown}><div class="story-text"><p class="who"><span class="mark mark-{kind(i)}">{MARKS[kind(i)]}</span><b>{h(i["source"])}</b> · <time datetime="{i["date"]}">{when(i["date"])}</time>{talk}</p>
<p><a class="line" href="{h(i["url"])}">{h(i["line"])}</a></p></div>{image}</li>"""


def strip(items, today=None):
    """Up to three items from the last seven days. Nothing at all when there are none."""
    since = ((today or date.today()) - timedelta(days=7)).isoformat()
    recent = [i for i in items if i["date"] >= since][:3]
    if not recent:
        return ""
    return f"""<section id="week" aria-labelledby="week-title"><div class="wide"><h2 id="week-title">This week</h2>
<ul class="stories">{"".join(row(i) for i in recent)}</ul><p><a class="deeper btn main" href="news.html">All latest →</a></p></div></section>"""


def page(items, visit=""):
    rows = "".join(row(i) for i in items)
    return shell("Latest", f"""<article id="news"><div class="title-row"><h1>Latest</h1>{follow("feed.xml")}</div>
<p class="lede">What people are saying about JEPA, newest first. Being listed here doesn’t mean a claim is true. New papers are on the <a href="papers.html">Papers</a> page.</p>
{f'<p id="only-new" class="since" hidden></p><ul class="stories">{rows}</ul>{visit}<p class="fine" id="masked">Anything older than 30 days gets masked.</p>' if items else '<p id="no-news">Nothing from the last 30 days yet.</p>' + visit}</article>""", page="news",
                 description="The latest posts, articles and videos about JEPA", head='<link rel="stylesheet" href="assets/front.css">',
                 theme="front", scripts=FOLLOW_SCRIPT)
