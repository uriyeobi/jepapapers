from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

ALLOWED_TAGS = frozenset(
    {
        "foundations",
        "video",
        "image",
        "robotics",
        "planning",
        "theory",
        "evaluation",
        "multimodal",
        "3d-spatial",
        "survey",
    }
)

REPO_RE = re.compile(r"https?://(?:github|gitlab)\.com/[^\s)>\]]+", re.I)


def load_prompt(path: Path) -> str:
    return path.read_text(encoding="utf-8").strip()


def _fallback_repo(abstract: str) -> str:
    m = REPO_RE.search(abstract or "")
    return m.group(0).rstrip(".,;") if m else ""


def _normalize_result(raw: dict[str, Any], abstract: str) -> dict[str, Any]:
    relevant = bool(raw.get("relevant"))
    tags = [t for t in (raw.get("tags") or []) if t in ALLOWED_TAGS]
    repo = (raw.get("repo") or "").strip() or _fallback_repo(abstract)
    if not relevant:
        return {
            "relevant": False,
            "reason": (raw.get("reason") or "not JEPA-central").strip(),
            "jepa_note": "",
            "tags": [],
            "repo": "",
        }
    return {
        "relevant": True,
        "reason": (raw.get("reason") or "JEPA-related").strip(),
        "jepa_note": (raw.get("jepa_note") or "").strip(),
        "tags": tags or ["foundations"],
        "repo": repo,
    }


def judge_paper(paper: dict[str, Any], prompt: str) -> tuple[dict[str, Any], str]:
    """Return (normalized judgment, model_name). Requires OPENAI_API_KEY."""
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY is required for the JEPA relevance gate")

    model = os.environ.get("OPENAI_MODEL", "").strip() or "gpt-4.1-mini"
    base_url = os.environ.get("OPENAI_BASE_URL", "").strip() or None

    from openai import OpenAI

    client = OpenAI(api_key=api_key, base_url=base_url) if base_url else OpenAI(api_key=api_key)

    user = {
        "id": paper["id"],
        "title": paper["title"],
        "primary_category": paper.get("primary_category", ""),
        "abstract": paper.get("abstract", ""),
    }

    completion = client.chat.completions.create(
        model=model,
        temperature=0,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": prompt},
            {
                "role": "user",
                "content": "Classify this paper.\n\n" + json.dumps(user, ensure_ascii=False),
            },
        ],
    )
    content = completion.choices[0].message.content or "{}"
    raw = json.loads(content)
    return _normalize_result(raw, paper.get("abstract", "")), model
