"""Optional, network-dependent: cache pinned arXiv PDFs as text for checking guide quotes.

Requires pypdf. The cache is git-ignored; existing files are never refetched.

Also caches full text (arXiv HTML first, PDF as fallback) for catalogue papers
by arXiv id, for evidence-based modality labelling: `fetch_papers`.
"""
import io
import re
import time
import urllib.request
from html.parser import HTMLParser
from pathlib import Path

from evidence import FULLTEXT, ROOT, read

BLOCK = {"p", "div", "section", "article", "h1", "h2", "h3", "h4", "li", "tr", "blockquote", "figure", "figcaption"}


class Stripper(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
        elif tag in BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def strip_html(html):
    parser = Stripper()
    parser.feed(html)
    text = re.sub(r"[ \t]+", " ", "".join(parser.parts))
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def download(url):
    request = urllib.request.Request(url, headers={"User-Agent": "jepapapers-pilot/0.1"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return response.read()


def fetch_text(name):
    """Full text for one arXiv name like 2612.28624v1: HTML first, then PDF. Returns (text, kind) or (None, '')."""
    try:
        text = strip_html(download(f"https://arxiv.org/html/{name}").decode("utf-8", "replace"))
        if len(text) > 8000:
            return text, "html"
    except Exception:
        pass
    try:
        import pypdf
        pages = pypdf.PdfReader(io.BytesIO(download(f"https://arxiv.org/pdf/{name}"))).pages
        return "\n".join(f"[[page {i}]]\n{page.extract_text()}" for i, page in enumerate(pages, 1)), "pdf"
    except Exception:
        return None, ""


def fetch_pdf_url(url):
    """Extract text from a public PDF URL. Returns text or None."""
    try:
        import pypdf
        raw = download(url)
        if not raw.startswith(b"%PDF"):
            return None
        pages = pypdf.PdfReader(io.BytesIO(raw)).pages
        text = "\n".join(f"[[page {i}]]\n{page.extract_text() or ''}" for i, page in enumerate(pages, 1))
        return text if len(text) > 500 else None
    except Exception:
        return None


def cache_name(paper):
    """Where this paper's cached text lives."""
    if paper.get("arxiv"):
        return f'{paper["arxiv"]}v{paper["version"]}.txt' if paper.get("version") else f'{paper["arxiv"]}.txt'
    if paper.get("version") and paper.get("id") and not str(paper["id"]).startswith(("title-", "doi-")):
        return f'{paper["id"]}v{paper["version"]}.txt'
    return f'{paper["id"]}.txt'


def fetch_added(papers, delay=2):
    """Cache public text for added papers that have an arXiv id or a PDF link. Skips existing files."""
    FULLTEXT.mkdir(exist_ok=True)
    fetched, missing = [], []
    for paper in papers:
        name = cache_name(paper)
        target = FULLTEXT / name
        if target.exists():
            fetched.append(paper["id"])
            continue
        text, kind = None, ""
        if paper.get("arxiv"):
            arxiv_name = f'{paper["arxiv"]}v{paper["version"]}' if paper.get("version") else paper["arxiv"]
            text, kind = fetch_text(arxiv_name)
        if not text and paper.get("pdf"):
            text, kind = fetch_pdf_url(paper["pdf"]), "pdf"
        if text:
            target.write_text(text, encoding="utf-8")
            fetched.append(paper["id"])
            print(f"Fetched {paper['id']} ({kind}, {len(text)} chars)", flush=True)
        else:
            missing.append(paper["id"])
            print(f"Missing {paper['id']}", flush=True)
        time.sleep(delay)
    return fetched, missing


def fetch_papers(names, delay=2):
    """Cache full text for arXiv names (id+version). Skips existing files. Returns (fetched, missing)."""
    FULLTEXT.mkdir(exist_ok=True)
    fetched, missing = [], []
    for name in names:
        target = FULLTEXT / f"{name}.txt"
        if target.exists():
            fetched.append(name)
            continue
        for attempt in range(3):
            text, kind = fetch_text(name)
            if text:
                target.write_text(text, encoding="utf-8")
                fetched.append(name)
                print(f"Fetched {name} ({kind}, {len(text)} chars)", flush=True)
                break
            time.sleep(5 * (attempt + 1))
        else:
            missing.append(name)
            print(f"Missing {name}", flush=True)
        time.sleep(delay)
    (FULLTEXT / "missing.json").write_text(
        __import__("json").dumps(sorted(set(missing) | (set(read(FULLTEXT / "missing.json")) if (FULLTEXT / "missing.json").exists() else set())), indent=1),
        encoding="utf-8")
    return fetched, missing


def main():
    import sys
    if len(sys.argv) > 1:
        # Catalogue mode: argument is a text file, one arXiv id per line.
        # Versions come from the saved catalogue capture when available.
        import json
        versions = {}
        capture = ROOT / "catalogue" / "arxiv.json"
        if capture.exists():
            versions = {r["id"]: r["version"] for r in json.loads(capture.read_text(encoding="utf-8"))["records"]}
        names = []
        for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines():
            pid = line.strip()
            if pid:
                match = re.fullmatch(r"(.+)v(\d+)", pid)
                names.append(pid if match and match.group(1) in versions and int(match.group(2)) == versions[match.group(1)]
                             else f"{pid}v{versions[pid]}" if pid in versions else pid)
        fetched, missing = fetch_papers(names)
        print(f"Done: {len(fetched)} cached, {len(missing)} missing")
        return
    import pypdf
    FULLTEXT.mkdir(exist_ok=True)
    for path in sorted((ROOT / "sources").glob("*.json")):
        source = read(path)
        name = f'{source["id"]}v{source["version"]}'
        target = FULLTEXT / f"{name}.txt"
        if target.exists():
            continue
        request = urllib.request.Request(f"https://arxiv.org/pdf/{name}",
                                         headers={"User-Agent": "jepapapers-pilot/0.1"})
        with urllib.request.urlopen(request, timeout=60) as response:
            pages = pypdf.PdfReader(io.BytesIO(response.read())).pages
        text = "\n".join(f"[[page {i}]]\n{page.extract_text()}" for i, page in enumerate(pages, 1))
        target.write_text(text, encoding="utf-8")
        print("Fetched", name)
        time.sleep(3)


if __name__ == "__main__":
    main()
