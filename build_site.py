#!/usr/bin/env python3
"""Generate the static site from data/site_papers.json.

CI deploys the built `site/` artifact; local `site/` is for preview only.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data" / "site_papers.json"
SITE = ROOT / "site"
PAPER_DIR = SITE / "paper"

MONTHS = [
    "",
    "Jan",
    "Feb",
    "Mar",
    "Apr",
    "May",
    "Jun",
    "Jul",
    "Aug",
    "Sep",
    "Oct",
    "Nov",
    "Dec",
]


def format_date(iso: str) -> str:
    dt = datetime.strptime(iso, "%Y-%m-%d")
    return f"{MONTHS[dt.month]} {dt.year}"


def authors_line(authors: list[str], limit: int = 4) -> str:
    if len(authors) <= limit:
        return ", ".join(authors)
    return ", ".join(authors[:limit]) + f", et al."


def meta_bits(paper: dict, *, link_tags: bool = False) -> str:
    parts = [
        escape(paper["id"]),
        format_date(paper["published"]),
    ]
    venue = (paper.get("venue") or "").strip()
    if venue:
        parts.append(escape(venue))
    parts.append(escape(paper["primary_category"]))
    tags = paper.get("tags") or []
    if tags:
        if link_tags:
            # Phase 0: tags are plain text (filters come later).
            parts.append(escape(tags[0]))
        else:
            parts.append(escape(", ".join(tags)))
    sep = '<span class="sep">·</span>'
    return sep.join(parts)


def link_row(paper: dict, *, relative_prefix: str = "") -> str:
    links = [
        f'<a href="{escape(paper["pdf_url"])}">PDF</a>',
        f'<a href="{escape(paper["abs_url"])}">abs</a>',
    ]
    repo = (paper.get("repo") or "").strip()
    if repo:
        links.append(f'<a href="{escape(repo)}">code</a>')
    sep = '<span class="sep">·</span>'
    return sep.join(links)


def paper_row(paper: dict) -> str:
    href = f'paper/{escape(paper["id"])}.html'
    return f"""      <li class="paper-row">
        <p class="paper-meta">{meta_bits(paper, link_tags=True)}</p>
        <h2 class="paper-title"><a href="{href}">{escape(paper["title"])}</a></h2>
        <p class="paper-note">{escape(paper["jepa_note"])}</p>
        <p class="paper-links">{link_row(paper)}</p>
      </li>"""


def render_index(papers: list[dict], generated: str) -> str:
    rows = "\n".join(paper_row(p) for p in papers)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Papers With JEPA</title>
  <meta name="description" content="A clean index of JEPA and JEPA-related papers.">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500&family=Source+Serif+4:opsz,wght@8..60,600&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="assets/styles.css">
</head>
<body>
  <header class="site-header">
    <div class="wrap">
      <h1 class="brand"><a href="index.html">Papers With JEPA</a></h1>
      <p class="tagline">Track JEPA and JEPA-related papers as they appear on arXiv.</p>
      <form class="search-shell" role="search" action="#" method="get" onsubmit="return false;">
        <label class="visually-hidden" for="q">Search</label>
        <input id="q" name="q" type="search" placeholder="Search titles, authors, notes…" autocomplete="off" disabled title="Search arrives in a later phase">
      </form>
    </div>
  </header>
  <main class="wrap">
    <ul class="paper-list">
{rows}
    </ul>
  </main>
  <footer class="site-footer">
    <div class="wrap">
      <p>{len(papers)} papers · updated {escape(generated)}</p>
    </div>
  </footer>
</body>
</html>
"""


def render_paper(paper: dict) -> str:
    repo = (paper.get("repo") or "").strip()
    code_link = f'<span class="sep">·</span><a href="{escape(repo)}">code</a>' if repo else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{escape(paper["title"])} · Papers With JEPA</title>
  <meta name="description" content="{escape(paper["jepa_note"])}">
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500&family=IBM+Plex+Sans:wght@400;500&family=Source+Serif+4:opsz,wght@8..60,600&display=swap" rel="stylesheet">
  <link rel="stylesheet" href="../assets/styles.css">
</head>
<body>
  <header class="site-header">
    <div class="wrap">
      <a class="back-link" href="../index.html">← All papers</a>
      <p class="brand brand--compact"><a href="../index.html">Papers With JEPA</a></p>
    </div>
  </header>
  <main class="wrap paper-page">
    <h1 class="paper-title">{escape(paper["title"])}</h1>
    <p class="paper-authors">{escape(authors_line(paper["authors"], limit=8))}</p>
    <p class="paper-meta">{meta_bits(paper)}</p>
    <aside class="note-block">
      <span class="note-label">Note</span>
      <p>{escape(paper["jepa_note"])}</p>
    </aside>
    <section class="abstract">
      <h2>Abstract</h2>
      <p>{escape(paper["abstract"])}</p>
    </section>
    <p class="paper-actions">
      <a href="{escape(paper["pdf_url"])}">PDF</a>
      <span class="sep">·</span>
      <a href="{escape(paper["abs_url"])}">arXiv</a>
      {code_link}
    </p>
  </main>
</body>
</html>
"""


def main() -> None:
    payload = json.loads(DATA.read_text(encoding="utf-8"))
    papers = sorted(payload["papers"], key=lambda p: p.get("published") or "", reverse=True)
    generated = payload.get("generated", "")

    # Remove stale paper pages so deletes/excludes do not linger.
    if PAPER_DIR.exists():
        for old in PAPER_DIR.glob("*.html"):
            old.unlink()
    PAPER_DIR.mkdir(parents=True, exist_ok=True)
    (SITE / "assets").mkdir(parents=True, exist_ok=True)

    (SITE / "index.html").write_text(render_index(papers, generated), encoding="utf-8")
    for paper in papers:
        path = PAPER_DIR / f'{paper["id"]}.html'
        path.write_text(render_paper(paper), encoding="utf-8")

    # Machine-readable copy for agents / downstream tools.
    shutil.copy2(DATA, SITE / "site_papers.json")
    (SITE / ".nojekyll").write_text("", encoding="utf-8")

    print(f"Built {len(papers)} papers → {SITE}")


if __name__ == "__main__":
    main()
