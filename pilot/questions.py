"""Open questions: evidence on each side, checked against the cached paper texts.

  python3 -B pilot/questions.py search 'regex' [limit] [2511.08544,2603.19312]
  python3 -B pilot/questions.py around 2511.08544 'exact words from the paper'
  python3 -B pilot/questions.py check research/night/some-draft.json
  python3 -B pilot/questions.py citations        # rebuild catalogue/citations.json
  python3 -B pilot/questions.py revisions        # digests for question_reviews.json

A question is shown when enough of its evidence has been cleared by a separate
reviewer. A held summary omits the one sentence on that problem. Held papers stay
off. Any edit changes the digest and voids the review.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

from evidence import FULLTEXT, ROOT, read, require, squash
from plain_text import only_drops_repeats

RUBRIC = "jepa-questions/1"
PRODUCER = "open-questions drafting agents"
MIN_PAPERS, MIN_SIDES = 6, 2
SUMMARY_FIELDS = ("question", "short", "why", "standing", "settle")
WORDS = {"answer": 25, "why": 45, "standing": 85, "settle": 80, "finding": 40, "setting": 25}
ITEM_FIELDS = ("paper", "side", "finding", "setting", "quote", "section")
REFERENCES = re.compile(r"^\s*(?:\d+\.?\s*)?(?:references|bibliography)\s*$", re.I | re.M)
PAGE = re.compile(r"\[\[page \d+\]\]")


def records():
    """Included papers by ID: the first arXiv capture, then the remaining added papers."""
    labels = read(ROOT / "catalogue" / "labels.json")
    papers = {r["id"]: r for r in read(ROOT / "catalogue" / "arxiv.json")["records"]
              if labels[r["id"]]["decision"] == "include"}
    for row in read(ROOT / "catalogue" / "added.json")["papers"]:
        papers[row["id"]] = row
    return papers


def text_of(record):
    names = []
    if record.get("arxiv"):
        names.append(f'{record["arxiv"]}v{record["version"]}.txt' if record.get("version") else f'{record["arxiv"]}.txt')
        names.append(f'{record["arxiv"]}.txt')
    if record.get("version") and record.get("id"):
        names.append(f'{record["id"]}v{record["version"]}.txt')
    if record.get("id"):
        names.append(f'{record["id"]}.txt')
    for name in names:
        path = FULLTEXT / name
        if path.exists():
            return PAGE.sub("", path.read_text(encoding="utf-8"))
    return None


def split_references(text):
    """(body, reference list). The first heading is often a table of contents, so the last one counts."""
    found = list(REFERENCES.finditer(text))
    return (text[:found[-1].start()], text[found[-1].start():]) if found else (text, "")


# ---- Validation -----------------------------------------------------------

def check_length(record, fields, where):
    for field in fields:
        words = len(record[field].split())
        require(words <= WORDS.get(field, words), f"{where}: {field} has {words} words, limit {WORDS.get(field)}")


def check_item(item, papers, where, texts=text_of):
    """Structure and an exact quote. Returns False when the full text is not cached."""
    for field in ITEM_FIELDS:
        require(str(item.get(field, "")).strip(), f"{where}: missing {field}")
    pid = item["paper"]
    check_length(item, ("finding", "setting"), f"{where}/{pid}")
    require(pid in papers, f"{where}: {pid} is not an included paper")
    require(20 <= len(item["quote"]) <= 420, f"{where}: {pid} quote must be 20 to 420 characters")
    require("shown" not in item or only_drops_repeats(item["shown"], item["quote"]), f"{where}: {pid} shown quote changes the words")
    quote = squash(item["quote"])
    if quote in squash(papers[pid]["abstract"]):
        return True
    text = texts(papers[pid])
    if text is None:
        return False
    require(quote in squash(text), f'{where}: quote not found in {pid}: {item["quote"][:80]}')
    return True


def check_question(q, papers, texts=text_of):
    """Validate one drafted question. Returns the evidence that could not be checked offline."""
    qid = q["id"]
    require(re.fullmatch(r"[a-z][a-z-]{2,30}", qid), f"{qid}: bad ID")
    for field in SUMMARY_FIELDS:
        require(q.get(field, "").strip(), f"{qid}: missing {field}")
    check_length(q, ("why", "standing", "settle", *(["answer"] if "answer" in q else [])), qid)
    require(len(q["question"]) <= 90 and len(q["short"]) <= 40, f"{qid}: question or short label too long")
    sides = {s["id"]: s["label"] for s in q["sides"]}
    require(2 <= len(sides) == len(q["sides"]) <= 4, f"{qid}: needs two to four distinct sides")
    require(all(len(label) <= 45 for label in sides.values()), f"{qid}: side label too long")
    seen, unchecked = set(), []
    for item in q["evidence"]:
        require(item["side"] in sides, f'{qid}: unknown side {item["side"]}')
        require(item["paper"] not in seen, f'{qid}: {item["paper"]} is listed twice')
        seen.add(item["paper"])
        if not check_item(item, papers, qid, texts):
            unchecked.append(f'{qid}: {item["paper"]}')
    return unchecked


# ---- Reviews --------------------------------------------------------------

def _hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def item_digest(q, item, papers):
    label = {s["id"]: s["label"] for s in q["sides"]}[item["side"]]
    return _hash([RUBRIC, PRODUCER, q["question"], label, {f: item[f] for f in ITEM_FIELDS}, papers[item["paper"]].get("version") or ""])


def summary_digest(q, cleared, papers):
    """The summary review also covers which evidence was cleared, so losing a paper reopens it."""
    return _hash([RUBRIC, PRODUCER, {f: q[f] for f in (*SUMMARY_FIELDS, "answer") if f in q}, q["sides"],
                  sorted(item_digest(q, i, papers) for i in cleared)])


def publish(q, cleared, papers, date, summary):
    """Keep the problem if enough papers remain. Omit the one sentence when the summary is held."""
    item = dict(q, evidence=[dict(i, version=papers[i["paper"]].get("version") or "") for i in cleared],
                reviewed=date)
    if not summary:
        item["answer"] = ""
    return item


def project(questions, papers, batch, texts=text_of):
    """Cleared questions only: (published, reasons for each one left out)."""
    require(batch["reviewer"].strip() and batch["reviewer"] != PRODUCER, "independent review required")
    reviews = {r["id"]: r for r in batch["records"]}
    require(len(reviews) == len(batch["records"]), "duplicate question review")
    ids = [q["id"] for q in questions]
    require(len(set(ids)) == len(ids), "duplicate question ID")

    def verdict(key, revision):
        review = reviews.pop(key, None)
        require(review, f"{key}: missing review")
        require(review["revision"] == revision, f"{key}: stale review")
        require(review["verdict"] in ("clear", "hold") and review["reason"].strip(), f"{key}: invalid verdict")
        return review["verdict"] == "clear"

    shown, dropped = [], {}
    for q in questions:
        check_question(q, papers, texts)
        cleared = [i for i in q["evidence"] if verdict(f'{q["id"]}/{i["paper"]}', item_digest(q, i, papers))]
        summary = verdict(q["id"], summary_digest(q, cleared, papers))
        sides = {i["side"] for i in cleared}
        if len(cleared) < MIN_PAPERS or len(sides) < MIN_SIDES:
            dropped[q["id"]] = f"{len(cleared)} cleared papers on {len(sides)} sides"
        else:
            shown.append(publish(q, cleared, papers, batch["date"], summary))
    require(not reviews, f"unknown review subject: {sorted(reviews)[:3]}")
    return shown, dropped


def project_settled(questions, papers, batch, texts=text_of):
    """Front papers need an independent review. A held summary hides the one sentence, not the problem."""
    require(batch["reviewer"].strip() and batch["reviewer"] != PRODUCER, "independent review required")
    reviews = {r["id"]: r for r in batch["records"]}
    require(len(reviews) == len(batch["records"]), "duplicate question review")
    ids = [q["id"] for q in questions]
    require(len(set(ids)) == len(ids), "duplicate question ID")

    def verdict(key, revision, required=True):
        review = reviews.pop(key, None)
        if review is None:
            require(not required, f"{key}: missing review")
            return True
        require(review["revision"] == revision, f"{key}: stale review")
        require(review["verdict"] in ("clear", "hold") and review["reason"].strip(), f"{key}: invalid verdict")
        return review["verdict"] == "clear"

    shown, dropped = [], {}
    for q in questions:
        check_question(q, papers, texts)
        cleared = []
        for item in q["evidence"]:
            key = f'{q["id"]}/{item["paper"]}'
            if verdict(key, item_digest(q, item, papers), required=bool(item.get("front"))):
                cleared.append(item)
        summary = verdict(q["id"], summary_digest(q, cleared, papers))
        sides = {i["side"] for i in cleared}
        if len(cleared) < 5 or len(sides) < MIN_SIDES:
            dropped[q["id"]] = f"{len(cleared)} cleared papers on {len(sides)} sides"
        else:
            shown.append(publish(q, cleared, papers, batch["date"], summary))
    require(not reviews, f"unknown review subject: {sorted(reviews)[:3]}")
    return shown, dropped


def approved_questions():
    if not (ROOT / "questions.json").exists():
        return []
    return project_settled(read(ROOT / "questions.json"), records(), read(ROOT / "question_reviews.json"))[0]


# ---- Citations inside the collection --------------------------------------

def citation_links(papers, titles, texts=text_of):
    """{citing: [cited]} from reference lists, by arXiv ID or a full, unambiguous title."""
    keys = {pid: squash(r["title"]) for pid, r in papers.items()}
    everything = [squash(t) for t in titles]
    usable = {pid: k for pid, k in keys.items() if len(k) >= 25 and sum(k in other for other in everything) == 1}
    links, missing = {}, []
    for pid, record in papers.items():
        text = texts(record)
        refs = split_references(text)[1] if text else ""
        if not refs:
            missing.append(pid)
            continue
        flat, numbers = squash(refs), set(re.findall(r"(?<!\d)\d{4}\.\d{5}(?!\d)", refs))
        found = sorted(o for o in papers if o != pid and (o in numbers or (o in usable and usable[o] in flat)))
        if found:
            links[pid] = found
    return links, sorted(missing)


def rebuild_citations():
    papers = records()
    titles = [r["title"] for r in read(ROOT / "catalogue" / "arxiv.json")["records"]]
    links, missing = citation_links(papers, titles)
    value = {"method": "reference lists matched by arXiv ID or full title", "no_reference_list": missing, "cites": links}
    (ROOT / "catalogue" / "citations.json").write_text(json.dumps(value, indent=1) + "\n", encoding="utf-8")
    print(f"{sum(map(len, links.values()))} links from {len(links)} papers; {len(missing)} without a readable reference list")


def citations():
    path = ROOT / "catalogue" / "citations.json"
    return read(path)["cites"] if path.exists() else {}


# ---- Search for the drafting agents ---------------------------------------

def search(pattern, limit=30, only=None):
    """Papers ranked by number of matches outside the reference list, with short excerpts."""
    regex, hits = re.compile(pattern, re.I), []
    for pid, record in records().items():
        if only and pid not in only:
            continue
        text = text_of(record)
        body = " ".join((split_references(text)[0] if text else record["abstract"]).split())
        found = list(regex.finditer(body))
        if found:
            hits.append((len(found), pid, record, body, found))
    hits.sort(key=lambda x: (-x[0], x[1]))
    print(f"{len(hits)} papers match")
    for n, pid, record, body, found in hits[:limit]:
        print(f'\n## {pid} ({record["submitted"]}) {record["title"]} [{n} matches]')
        last = -1000
        shown = 0
        for m in found:
            if m.start() - last < 500 or shown == (12 if only else 3):
                continue
            last, shown = m.start(), shown + 1
            print("  - …" + body[max(0, m.start() - 180):m.end() + 220] + "…")


def around(pid, words, width=1500):
    """The passage surrounding a quote, for checking context."""
    record = records()[pid]
    body = " ".join(((text_of(record) or "") + "\n" + record["abstract"]).split())
    place, letters = [], []
    for i, c in enumerate(body):
        for s in squash(c):
            letters.append(s)
            place.append(i)
    at = "".join(letters).find(squash(words))
    require(at >= 0, f"not found in {pid}")
    end = place[min(len(place) - 1, at + len(squash(words)))]
    print(f'{pid} v{record["version"]}: {record["title"]}\n…{body[max(0, place[at] - width):end + width]}…')


def main(argv):
    command, *rest = argv or ["check"]
    if command == "search":
        search(rest[0], int(rest[1]) if len(rest) > 1 else 30, set(rest[2].split(",")) if len(rest) > 2 else None)
    elif command == "around":
        around(rest[0], rest[1])
    elif command == "citations":
        rebuild_citations()
    elif command == "check":
        value = read(Path(rest[0]) if rest else ROOT / "questions.json")
        papers = records()
        for q in value if isinstance(value, list) else [value]:
            unchecked = check_question(q, papers)
            count = {s["label"]: sum(i["side"] == s["id"] for i in q["evidence"]) for s in q["sides"]}
            print(f'{q["id"]}: valid, {len(q["evidence"])} papers {count}, {len(unchecked)} quotes not checkable offline')
    elif command == "revisions":
        papers, held = records(), set()
        if (ROOT / "question_reviews.json").exists():
            held = {r["id"] for r in read(ROOT / "question_reviews.json")["records"] if r["verdict"] == "hold"}
        for q in read(ROOT / "questions.json"):
            for i in q["evidence"]:
                print(f'{q["id"]}/{i["paper"]}', item_digest(q, i, papers))
            print(q["id"], summary_digest(q, [i for i in q["evidence"] if f'{q["id"]}/{i["paper"]}' not in held], papers))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
