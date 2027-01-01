---
name: audit-release
description: Run offline validation and independent audit checks on a frozen pilot snapshot before preview or release.
disable-model-invocation: true
---

# Audit Pilot Release

1. Run `python3 -B pilot/evidence.py` and `python3 -B -m unittest discover -s pilot -v`.
2. Confirm no held or excluded records appear in the public projection (`pilot/preview/site_papers.json`).
3. Confirm ID parity across `pilot/preview/site_papers.json`, `pilot/preview/index.html`, and `pilot/preview/paper/*.html`.
4. Launch `jepa-auditor` in a separate context to review claims against abstracts.
5. Report any blockers before approving a release.
