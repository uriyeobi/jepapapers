"""The owner's approval lists for Latest and for new papers, each kept as one GitHub issue. Run by .github/workflows/daily.yml.

  python3 -B pilot/latest_issue.py read     approve the items whose boxes are ticked
  python3 -B pilot/latest_issue.py write    list the items still waiting
  python3 -B pilot/latest_issue.py read papers     add or skip the papers whose boxes are ticked
  python3 -B pilot/latest_issue.py write papers    list the papers still waiting

Anyone can open an issue on a public repository, so only the issue made by the workflow itself counts.
Only people with write access can tick a box in it.
"""
import json
import os
import re
import sys
import urllib.request

import daily_papers
import news

TITLE = "Latest: tick what to show"
BOT = "github-actions[bot]"
PAPERS = "Papers: tick what to add"
BOX = re.compile(r"^- \[([ xX])\] <!-- ([\w.:-]+) -->", re.M)
LIMIT = 60000       # GitHub refuses an issue over 65,536 characters


def ticked(body):
    return [name for mark, name in BOX.findall(body or "") if mark != " "]


def safe(text):
    """Outside titles are plain text here: no links, tags, formatting or @mentions."""
    return re.sub(r"([\\`*_{}\[\]<>()#|~!&])", r"\\\1", " ".join(text.split())).replace("@", "@\u200b")


def body(waiting, shown):
    rows = []
    for i in sorted(waiting, key=lambda i: (i["date"], i["id"]), reverse=True)[:100]:
        notes = "".join(f" · _{flag}_" for flag in news.flags(i, shown))
        rows.append(f'- [ ] <!-- {i["id"]} --> {i["date"]} · {safe(i["source"])} · {safe(i["line"] or i["title"])} · <{i["url"].replace(">", "%3E")}>{notes}')
    return ("Tick an item to put it on Latest. The site updates a few minutes later. "
            "Its text is what you see here. Leave the rest: they drop off after 30 days.\n\n" + ("\n".join(rows) or "Nothing is waiting."))


def approve(names):
    """Ticked items go live as listed. One without a line uses the source's own title."""
    box, ready = news.load(), []
    waiting = {i["id"]: i for i in news.candidates(box)}
    for name in names:
        i = waiting.get(name)
        if not i:
            continue
        if not i["line"]:
            words = i["title"].split()
            i["line"] = " ".join(words[:news.LIMIT]) + ("…" if len(words) > news.LIMIT else "")
        if news.problems(i):
            print("cannot show", name, news.problems(i))
            continue
        i["approved"] = news.digest(i)
        ready.append(name)
    news.save(box)
    return ready


def call(method, path, data=None):
    request = urllib.request.Request(f'https://api.github.com/repos/{os.environ["GITHUB_REPOSITORY"]}/{path}', method=method,
                                     data=json.dumps(data).encode() if data else None,
                                     headers={"Authorization": f'Bearer {os.environ["GITHUB_TOKEN"]}', "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())


def current(title=TITLE):
    issues = call("GET", "issues?state=open&per_page=100&creator=" + BOT.replace("[", "%5B").replace("]", "%5D"))
    return next((i for i in issues if i["title"] == title and i["user"]["login"] == BOT), None)


def plain(text):
    """safe(), and bare web addresses stay text too."""
    return safe(text).replace("://", ":\u200b//").replace("www.", "www\u200b.")


def papers_body(waiting, both=()):
    text = ("Tick Add to put a paper on the Papers page, or Skip to drop it for good. "
            "The site updates a few minutes later and shows the record listed here. Unticked papers keep waiting.\n")
    waiting = sorted(waiting, key=lambda p: (p["submitted"], p["id"]), reverse=True)
    for n, p in enumerate(waiting):
        pid = p["id"]
        note = "\n\n_Both boxes were ticked, so nothing changed._" if pid in both else ""
        entry = (f'\n**{p["submitted"]} · {plain(p["title"][:300])}** <https://arxiv.org/abs/{pid}v{p["version"]}>\n\n'
                 f'> {plain(daily_papers.mention(p))}{note}\n\n'
                 f'- [ ] <!-- add:{pid} --> Add\n- [ ] <!-- skip:{pid} --> Skip\n')
        if len(text) + len(entry) > LIMIT:
            return text + f"\n{len(waiting) - n} more will appear here once some of these are settled.\n"
        text += entry
    return text if waiting else text + "\nNothing is waiting.\n"


def choices(body):
    """Add, skip, or neither when both boxes of one paper are ticked."""
    marks = ticked(body)
    add = {m[4:] for m in marks if m.startswith("add:")}
    skip = {m[5:] for m in marks if m.startswith("skip:")}
    return sorted(add - skip), sorted(skip - add), add & skip


def publish(issue, title, text):
    call("PATCH", f'issues/{issue["number"]}', {"body": text}) if issue else call("POST", "issues", {"title": title, "body": text})


def papers_main(command):
    issue = current(PAPERS)
    add, skip, both = choices(issue["body"] if issue else "")
    if command == "read":
        print(len(daily_papers.decide(add, "added")), "papers added,", len(daily_papers.decide(skip, "skipped")), "skipped")
    elif command == "write":
        waiting = daily_papers.having("waiting")
        if {p["id"] for p in waiting} & {*add, *skip}:
            print("New ticks arrived during this run; the next run reads them.")
            return
        publish(issue, PAPERS, papers_body(waiting, both))
    else:
        raise SystemExit(__doc__)


def main(command, which="latest"):
    if which == "papers":
        return papers_main(command)
    issue = current()
    if command == "read":
        print(len(approve(ticked(issue["body"]))) if issue else 0, "approved")
    elif command == "write":
        text = body(news.candidates(news.load()), news.latest())
        publish(issue, TITLE, text)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(*sys.argv[1:] or [""])
