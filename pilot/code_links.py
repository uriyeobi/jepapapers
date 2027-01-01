"""Code links for papers on the site.

The build reads a repository named in the abstract or arXiv comment. Links found
only in the full text live in catalogue/code.json, because the full texts are
not published. That file can also replace or block a link from the abstract.
"""
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from evidence import ROOT, read

CODE = ROOT / "catalogue" / "code.json"
HOSTS = ("github.com", "gitlab.com", "codeberg.org", "bitbucket.org")
REPO = re.compile(
    r"(?:https?://)?(?:www\.)?(github\.com|gitlab\.com|codeberg\.org|bitbucket\.org)/"
    r"([\w.\-]+)/([\w.\-]*\w)",
    re.I,
)
SKIP_OWNERS = {
    "features", "topics", "settings", "orgs", "marketplace", "sponsors", "about",
    "pricing", "login", "signup", "collections", "events", "explore", "notifications",
    "pulls", "issues", "codespaces", "apps", "security", "customer-stories", "readme",
}
SKIP_REPOS = {"blob", "tree", "raw", "wiki", "releases", "issues", "pull", "commit"}


def tidy(url):
    """A repository home page, or empty if the address is not one."""
    if not url:
        return ""
    parts = urlsplit(url if "://" in url else "https://" + url)
    host = parts.netloc.lower().removeprefix("www.")
    bits = [b for b in parts.path.split("/") if b]
    if host not in HOSTS or len(bits) < 2:
        return ""
    owner, repo = bits[0], bits[1].removesuffix(".git")
    # A missing space sometimes glues the next word on: ACG-WAM.Website
    repo = re.sub(r"\.[A-Z].*$", "", repo).rstrip(".-")
    if owner.lower() in SKIP_OWNERS or repo.lower() in SKIP_REPOS or not repo:
        return ""
    return f"https://{host}/{owner}/{repo}"


def found_in(text):
    """Repository addresses in reading order, without repeats."""
    out = []
    for match in REPO.finditer(text or ""):
        url = tidy(f"https://{match.group(1)}/{match.group(2)}/{match.group(3)}")
        if url and url not in out:
            out.append(url)
    return out


def from_record(record):
    """One repository named in the abstract, comment or URL. Several names are left out."""
    text = " ".join(str(record.get(k) or "") for k in ("abstract", "comment", "url"))
    hits = found_in(text)
    return hits[0] if len(hits) == 1 else ""


def load():
    return read(CODE) if CODE.exists() else {"found": {}, "block": []}


def resolve(paper_id, record, saved=None):
    saved = load() if saved is None else saved
    if paper_id in saved.get("block", []):
        return ""
    kept = saved.get("found", {}).get(paper_id)
    if kept:
        return tidy(kept["url"] if isinstance(kept, dict) else kept)
    return from_record(record or {})


def attach(papers, records):
    saved = load()
    for paper in papers:
        paper["code"] = resolve(paper["id"], records.get(paper["id"]), saved)
    return papers
