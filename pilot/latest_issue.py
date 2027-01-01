"""The owner's approval list for Latest, kept as one GitHub issue. Run by .github/workflows/daily.yml.

  python3 -B pilot/latest_issue.py read     approve the items whose boxes are ticked
  python3 -B pilot/latest_issue.py write    list the items still waiting

Anyone can open an issue on a public repository, so only the issue made by the workflow itself counts.
Only people with write access can tick a box in it.
"""
import json
import os
import re
import sys
import urllib.request

import news

TITLE = "Latest: tick what to show"
BOT = "github-actions[bot]"
BOX = re.compile(r"^- \[([ xX])\] <!-- ([\w-]+) -->", re.M)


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


def current():
    issues = call("GET", "issues?state=open&per_page=100&creator=" + BOT.replace("[", "%5B").replace("]", "%5D"))
    return next((i for i in issues if i["title"] == TITLE and i["user"]["login"] == BOT), None)


def main(command):
    issue = current()
    if command == "read":
        print(len(approve(ticked(issue["body"]))) if issue else 0, "approved")
    elif command == "write":
        text = body(news.candidates(news.load()), news.latest())
        call("PATCH", f'issues/{issue["number"]}', {"body": text}) if issue else call("POST", "issues", {"title": TITLE, "body": text})
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(*sys.argv[1:] or [""])
