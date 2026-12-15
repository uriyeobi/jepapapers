from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import quote
from urllib.request import Request, urlopen

USER_AGENT = "papers-with-jepa/0.1 (mailto:noreply@example.com)"


def _get_json(url: str) -> dict[str, Any] | None:
    try:
        req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        with urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def _short_venue(name: str, year: int | None) -> str:
    name = re.sub(r"\s+", " ", name).strip()
    # Common shortenings
    replacements = [
        (r"(?i)^proceedings of the ieee/cvf conference on computer vision and pattern recognition.*", "CVPR"),
        (r"(?i)^ieee/cvf.*computer vision and pattern recognition.*", "CVPR"),
        (r"(?i).*international conference on learning representations.*", "ICLR"),
        (r"(?i).*neural information processing systems.*", "NeurIPS"),
        (r"(?i).*international conference on machine learning.*", "ICML"),
        (r"(?i).*transactions on machine learning research.*", "TMLR"),
        (r"(?i).*european conference on computer vision.*", "ECCV"),
        (r"(?i).*international conference on computer vision.*", "ICCV"),
    ]
    short = name
    for pat, label in replacements:
        if re.search(pat, name):
            short = label
            break
    if year:
        return f"{short} {year}"
    return short


def lookup_venue(arxiv_id: str) -> str:
    """Best-effort venue string via OpenAlex; empty on miss/failure."""
    url = f"https://api.openalex.org/works/https://arxiv.org/abs/{quote(arxiv_id)}"
    data = _get_json(url)
    if not data:
        return ""

    # Prefer primary location source display name
    loc = data.get("primary_location") or {}
    source = loc.get("source") or {}
    name = (source.get("display_name") or "").strip()
    year = data.get("publication_year")
    # Skip host venues that are just arXiv
    if not name or re.search(r"(?i)\barxiv\b", name):
        # try alternate locations
        for alt in data.get("locations") or []:
            src = (alt.get("source") or {}).get("display_name") or ""
            if src and not re.search(r"(?i)\barxiv\b", src):
                name = src
                break
        else:
            return ""
    return _short_venue(name, year if isinstance(year, int) else None)
