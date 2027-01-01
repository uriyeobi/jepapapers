"""Offline eligibility and review checks. No network or model client."""
import hashlib
import json
import re
import unicodedata
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RUBRIC = "jepa-only/1"
PRODUCER = "pilot-editor"
CARD_RUBRIC = "jepa-question/1"
CARD_VERSIONS = {
    "2301.08243": 3, "2307.12698": 1, "2311.15830": 3, "2403.00504": 1, "2404.08471": 1,
    "2506.09985": 1, "2511.08544": 3, "2512.10942": 2, "2612.16795": 1, "2612.23371": 1,
    "2612.24096": 1, "2612.24160": 1, "2612.24257": 1, "2612.24306": 1, "2612.24874": 1,
}
GUIDE_RUBRIC = "jepa-guide/1"
GUIDE_KINDS = ("idea", "diagram", "contrast", "target", "collapse", "condition", "use", "start", "takeaway", "alias")
STATUSES = ("supported", "contested", "open")
FULLTEXT = ROOT / "fulltext"
ROLES = ("Core", "Extension", "Investigation")
MODALITIES = ("Image", "Video", "Audio", "Language", "Action", "Structured", "Unspecified")
YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
TALK_SECTIONS = ("Intro to JEPA", "Randall Balestriero", "Yann LeCun", "Other researchers")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(source, draft):
    record = [RUBRIC, PRODUCER, source, draft]
    return hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def check(source, draft):
    pid = draft["id"]
    require(re.fullmatch(r"\d{4}\.\d{4,5}", pid) and source["id"] == pid, "ID mismatch")
    require(type(source["version"]) is int and source["version"] > 0, f"{pid}: unknown revision")
    require(date.fromisoformat(source["submitted"]) <= date.fromisoformat(draft["added"]), "impossible dates")
    require(datetime.fromisoformat(source["retrieved"]).tzinfo, "missing capture timezone")
    require(source["title"].strip() and isinstance(source["authors"], list) and source["authors"]
            and all(a.strip() for a in source["authors"]), "missing metadata")
    require(draft["decision"] in ("include", "hold", "exclude"), "invalid screening verdict")
    require(draft["reason"].strip(), "missing rationale")
    quotes = draft["evidence"]
    require(isinstance(quotes, list) and quotes and all(
        isinstance(q, str) and len(q.strip()) >= 10 and q in source["abstract"] for q in quotes
    ), f"{pid}: missing or unmatched abstract passage")
    if draft["decision"] != "include":
        return
    require(draft["role"] in ROLES, "invalid role")
    require(isinstance(draft["modalities"], list) and draft["modalities"]
            and set(draft["modalities"]) <= set(MODALITIES), "invalid modalities")
    require(draft["name"].strip() and 0 < len(draft["idea"].split()) <= 30
            and draft["detail"].strip(), f"{pid}: incomplete card or long idea")
    require(re.search(r"jepa|joint[- ]embedding predictive", source["abstract"], re.I),
            "manual exception required: no explicit JEPA anchor")
    # This pilot doesn't support comparative results. They need structured evidence.
    require(not re.search(r"%|\boutperform\w*|\bsignificantly\b|\bbetter than\b|\bsuperior\b",
                          draft["idea"] + " " + draft["detail"], re.I), "comparison requires separate review")


def candidates():
    seen = set()
    for draft in read(ROOT / "screening.json"):
        pid = draft["id"]
        require(re.fullmatch(r"\d{4}\.\d{4,5}", pid) and pid not in seen, "invalid or duplicate ID")
        seen.add(pid)
        source = read(ROOT / "sources" / f"{pid}.json")
        check(source, draft)
        yield source, draft


def project(source, draft, review):
    """Explicit public fields only. A held candidate cannot be approved by accident."""
    check(source, draft)
    pid = draft["id"]
    require(review["id"] == pid and review["revision"] == digest(source, draft), f"{pid}: stale review")
    require(review["reviewer"].strip() and review["reviewer"] != PRODUCER and review["reason"].strip(),
            "independent review required")
    require(date.fromisoformat(review["date"]) >= datetime.fromisoformat(source["retrieved"]).date(),
            "review predates source")
    require(review["verdict"] in ("clear", "hold", "exclude"), "invalid audit verdict")
    if review["verdict"] != "clear":
        return None
    require(draft["decision"] == "include", "screening blocked this record")
    version = source["version"]
    return {
        **{k: source[k] for k in ("id", "version", "title", "authors", "submitted")},
        **{k: draft[k] for k in ("name", "role", "modalities", "idea", "detail", "added", "evidence")},
        "reviewed": review["date"],
        "source": f"https://arxiv.org/abs/{pid}v{version}",
        "pdf": f"https://arxiv.org/pdf/{pid}v{version}",
    }


def approved():
    batch = read(ROOT / "reviews.json")
    reviews = batch["records"]
    lookup = {r["id"]: dict(r, reviewer=batch["reviewer"], date=batch["date"]) for r in reviews}
    require(len(lookup) == len(reviews), "duplicate review")
    papers = []
    for source, draft in candidates():
        review = lookup.pop(draft["id"], None)
        require(review, f"{draft['id']}: missing review")
        row = project(source, draft, review)
        if row:
            papers.append(row)
    require(not lookup, "unknown review subject")
    return sorted(papers, key=lambda p: (p["submitted"], p["id"]), reverse=True)


def card_revision(source, card):
    """Check the private abstract evidence and fingerprint this exact draft."""
    pid = card["id"]
    require(pid in CARD_VERSIONS and pid == source["id"] and type(card["version"]) is int
            and card["version"] == CARD_VERSIONS[pid] == source["version"], f"{pid}: unpinned card")
    require(isinstance(card["bullets"], list) and 2 <= len(card["bullets"]) <= 3,
            f"{pid}: expected two or three contributions")
    for claim in [card["question"], *card["bullets"]]:
        text, quote = claim["text"], claim["quote"]
        require(isinstance(text, str) and text.strip(), f"{pid}: empty claim")
        require(isinstance(quote, str) and len(quote.strip()) >= 10 and quote in source["abstract"],
                f"{pid}: unmatched abstract evidence")
    question = card["question"]["text"].strip()
    require(question.endswith("?") and question.count("?") == 1, f"{pid}: expected one question")
    record = [CARD_RUBRIC, PRODUCER, source, card]
    return hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def project_cards(cards, sources, batch):
    """Only expose approved prose. Missing, held and stale verdicts leave the abstract in place."""
    reviews = {r["id"]: r for r in batch["records"]}
    require(len(reviews) == len(batch["records"]), "duplicate card review")
    require(batch["reviewer"].strip() not in ("", PRODUCER), "independent card review required")
    cleared, seen = {}, set()
    for card in cards:
        pid = card["id"]
        require(pid in sources and pid not in seen, f"{pid}: unknown or duplicate card")
        seen.add(pid)
        revision = card_revision(sources[pid], card)
        review = reviews.pop(pid, None)
        if not review:
            continue
        require(review["verdict"] in ("clear", "hold") and review["reason"].strip(), "invalid card verdict")
        require(date.fromisoformat(batch["date"]) >= datetime.fromisoformat(sources[pid]["retrieved"]).date(),
                "card review predates source")
        if review["verdict"] == "clear" and review["revision"] == revision:
            cleared[pid] = {"question": card["question"]["text"],
                            "bullets": [b["text"] for b in card["bullets"]]}
    require(not reviews, "unknown card review subject")
    return cleared


def approved_cards(papers):
    sources = {p["id"]: read(ROOT / "sources" / f'{p["id"]}.json') for p in papers
               if CARD_VERSIONS.get(p["id"]) == p["version"]}
    return project_cards(read(ROOT / "card_notes.json"), sources, read(ROOT / "card_reviews.json"))


def squash(text):
    """Letters and digits only: PDF extraction loses spaces, hyphens and line breaks."""
    return "".join(c for c in unicodedata.normalize("NFKD", text).lower() if c.isalnum())


def guide_digest(item, versions):
    pinned = {s["paper"]: versions[s["paper"]] for s in item["sources"]}
    record = [GUIDE_RUBRIC, PRODUCER, item, pinned]
    return hashlib.sha256(json.dumps(record, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def load_talks():
    """Full Guide catalogue snapshot. Empty or missing file is fine offline."""
    path = ROOT / "talks.json"
    if not path.exists():
        return []
    talks = read(path)
    require(isinstance(talks, list), "talks.json must be a list")
    seen = set()
    for talk in talks:
        tid = talk["id"]
        require(tid not in seen, f"{tid}: duplicate talk ID")
        seen.add(tid)
        require(talk.get("youtube_id") == tid, f"{tid}: id must match youtube_id")
        require(talk.get("title", "").strip() and talk.get("byline", "").strip()
                and talk.get("duration", "").strip(), f"{tid}: incomplete talk metadata")
        require(talk.get("section") in TALK_SECTIONS, f"{tid}: unknown section")
        require(YOUTUBE_ID.fullmatch(talk.get("youtube_id", "")), f"{tid}: invalid YouTube id")
        require(talk.get("jepa_wiki_url") == f"https://jepa.wiki/talks/{tid}/",
                f"{tid}: jepa.wiki talk URL required")
        chapters = talk.get("chapters")
        require(isinstance(chapters, list), f"{tid}: chapters must be a list")
        times = set()
        for ch in chapters:
            require(type(ch.get("t")) is int and ch["t"] >= 0 and ch.get("label", "").strip(),
                    f"{tid}: invalid chapter")
            require(ch["t"] not in times, f"{tid}: duplicate chapter time")
            times.add(ch["t"])
    return talks


def check_guide(items, papers, sources, fulltext=FULLTEXT):
    """Validate every guide statement. Returns passages that could not be checked offline."""
    allowed = {p["id"] for p in papers}
    seen, unchecked = set(), []
    for item in items:
        gid = item["id"]
        require(gid not in seen, f"{gid}: duplicate guide ID")
        seen.add(gid)
        require(item["kind"] in GUIDE_KINDS, f"{gid}: unknown kind")
        require(item["text"].strip(), f"{gid}: empty statement")
        require(item["sources"], f"{gid}: unsourced statement")
        cited = [s["paper"] for s in item["sources"]]
        require(set(cited) <= allowed, f"{gid}: cites an unknown or held paper")
        if "paper" in item:
            require(item["paper"] in cited, f"{gid}: no source from its own paper")
        if item["kind"] == "takeaway":
            require(item.get("status") in STATUSES, f"{gid}: invalid status")
        if item["kind"] == "start":
            require("paper" in item and item.get("caveat", "").strip() and item.get("read", "").strip(),
                    f"{gid}: incomplete start card")
        for s in item["sources"]:
            source, quote = sources[s["paper"]], squash(s["quote"])
            require(s["section"].strip() and len(quote) >= 10, f"{gid}: missing section or passage")
            if quote in squash(source["abstract"]):
                continue
            path = fulltext / f'{s["paper"]}v{source["version"]}.txt'
            if not path.exists():
                unchecked.append(f'{gid}: {s["paper"]} {s["section"]}')
                continue
            text = re.sub(r"\[\[page \d+\]\]", "", path.read_text(encoding="utf-8"))
            require(quote in squash(text), f'{gid}: passage not found in {s["paper"]}: {s["quote"]}')
    return unchecked


def guide_inputs():
    papers = approved()
    sources = {p["id"]: read(ROOT / "sources" / f'{p["id"]}.json') for p in papers}
    return read(ROOT / "guide.json"), papers, sources


def project_guide(items, papers, sources, batch):
    """Cleared statements only. A changed statement or source revision needs a new review."""
    check_guide(items, papers, sources)
    require(batch["reviewer"].strip() and batch["reviewer"] != PRODUCER, "independent review required")
    reviews = {r["id"]: r for r in batch["records"]}
    require(len(reviews) == len(batch["records"]), "duplicate guide review")
    versions = {pid: s["version"] for pid, s in sources.items()}
    cleared = []
    for item in items:
        review = reviews.pop(item["id"], None)
        require(review, f'{item["id"]}: missing guide review')
        require(review["revision"] == guide_digest(item, versions), f'{item["id"]}: stale guide review')
        require(review["verdict"] in ("clear", "hold") and review["reason"].strip(), "invalid guide verdict")
        if review["verdict"] == "clear":
            pinned = [dict(s, version=versions[s["paper"]]) for s in item["sources"]]
            cleared.append(dict(item, sources=pinned, reviewed=batch["date"]))
    require(not reviews, "unknown guide review subject")
    return cleared


def approved_guide():
    items, papers, sources = guide_inputs()
    return project_guide(items, papers, sources, read(ROOT / "guide_reviews.json"))


if __name__ == "__main__":
    for source, draft in candidates():
        print(draft["id"], digest(source, draft))
    items, papers, sources = guide_inputs()
    unchecked = check_guide(items, papers, sources)
    versions = {pid: s["version"] for pid, s in sources.items()}
    for item in items:
        print(item["id"], guide_digest(item, versions))
    talks = load_talks()
    print(f"{len(items)} guide statements valid; {len(talks)} talks; {len(unchecked)} passages not checked (run fulltext.py)")
    for card in read(ROOT / "card_notes.json"):
        print("card", card["id"], card_revision(sources[card["id"]], card))
    print(f"{len(approved_cards(papers))}/{len(CARD_VERSIONS)} cards cleared")
