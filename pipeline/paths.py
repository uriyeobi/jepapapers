from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
QUERIES = DATA / "queries.yaml"
SITE_PAPERS = DATA / "site_papers.json"
DECISIONS = DATA / "decisions.jsonl"
OVERRIDES = DATA / "overrides.json"
GATE_PROMPT = Path(__file__).resolve().parent / "prompts" / "jepa_gate.md"
