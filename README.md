# Papers With JEPA

A clean index of **JEPA and JEPA-related** papers — search, skim a note, open the PDF.

JEPA (Joint Embedding Predictive Architecture) is a promising direction for representation learning, prediction, and planning, often contrasted with transformer LLM/VLM stacks. This site exists to make that niche easy to browse as it grows.

**Scope:** papers about JEPA or clear JEPA descendants/extensions only. General world-model work with no JEPA connection is out of scope.

## Status

| Phase | Goal | Status |
| --- | --- | --- |
| **0 — Skeleton** | Design system, home + paper pages, fixture JSON | Done |
| **1 — Navigate** | Working search, time/tag filters, sparse stats | Later |
| **2 — Ingest** | Daily arXiv fetch + JEPA-only LLM gate + Pages deploy | Ready |

## Preview locally

```bash
python3 build_site.py
python3 -m http.server 8000 --directory site
```

Open [http://localhost:8000](http://localhost:8000).

## Data

Source of truth for the catalogue:

- [`data/site_papers.json`](data/site_papers.json) — accepted papers (UI + deploy)
- [`data/decisions.jsonl`](data/decisions.jsonl) — append-only accept/skip ledger (never re-judges an id)
- [`data/queries.yaml`](data/queries.yaml) — narrow arXiv queries + seed ids
- [`data/overrides.json`](data/overrides.json) — human force include/exclude / field edits

Optional `venue` on each paper is a short conference/journal name (e.g. `CVPR 2023`); leave blank for preprints. Regenerate HTML with `python3 build_site.py`. CI deploys the built `site/` artifact; local `site/` is for preview.

## Ingest (Phase 2)

Daily GitHub Action (12:00 UTC) plus manual `workflow_dispatch`:

1. Fetch candidates with JEPA-focused arXiv queries + seed ids  
2. Judge **new** ids only (LLM gate)  
3. Merge accepts into `site_papers.json`, append decisions  
4. Commit **data/** changes  
5. Build `site/` and deploy to GitHub Pages  

### Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r pipeline/requirements.txt

# List unseen candidates without calling the LLM
python -m pipeline --dry-run

export OPENAI_API_KEY=sk-...
# optional: export OPENAI_MODEL=gpt-4.1-mini
python -m pipeline
python3 build_site.py
```

### GitHub setup

1. Push this repo to GitHub and enable **Pages** → Source: **GitHub Actions**  
2. Add prepaid API credit at [OpenAI Billing](https://platform.openai.com/settings/organization/billing/) (ChatGPT Plus does **not** fund the API)  
3. Add repository secret `OPENAI_API_KEY`  
4. Optional repo variables: `OPENAI_MODEL` (default `gpt-4o-mini`), `OPENAI_BASE_URL` (OpenAI-compatible endpoint; must include `https://`)  
5. Run **Actions → Daily JEPA ingest → Run workflow** (optional input `max_new=1` for a cheap smoke test)

The workflow always builds and deploys `site/` even if ingest fails, so the catalogue can go live before the first successful LLM pass. Ingest failures still mark the job red.

### Overrides

In [`data/overrides.json`](data/overrides.json):

```json
{
  "2301.08243": {
    "venue": "CVPR 2023",
    "jepa_note": "Custom note."
  },
  "9999.99999": {
    "exclude": true
  },
  "2501.00001": {
    "include": true,
    "tags": ["foundations", "theory"],
    "jepa_note": "Force-include with this note."
  }
}
```

`include` still requires the paper to appear in an arXiv fetch/seed result for that run.

## License

MIT — see [LICENSE](LICENSE).
