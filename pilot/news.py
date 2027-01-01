"""The Latest page: collected from free sources, shown only after the owner approves (network).

  python3 -B pilot/news.py collect [days]        gather new items into news_inbox.json, then refresh the post counts
  python3 -B pilot/news.py views                 refresh only the views and likes of the two posts on Home
  python3 -B pilot/news.py pictures              save a picture for each shown video and project, and delete unused ones
  python3 -B pilot/news.py add URL [YYYY-MM-DD]  add a link from X, LinkedIn, Reddit or anywhere else
  python3 -B pilot/news.py list                  show the drafts and what is already approved
  python3 -B pilot/news.py approve ID...         owner only: approve items exactly as they read now
  python3 -B pilot/news.py skip ID...            never offer these items again

Latest holds every approved item from the last 30 days, and one item per source except X and YouTube.
Papers, Medium, videos that are not in English and general introductions to JEPA are left out.
YouTube videos and X posts need at least 1,000 views. An approval is tied to the wording.
Editing an approved item takes it off the page until it is approved again.
"""
import hashlib
import html
import html.parser
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

from collect import get
from evidence import ROOT, require
import news_page
from news_page import has_picture

INBOX = ROOT / "news_inbox.json"
VIEWS = ROOT / "views.json"
PICTURES = ROOT / "pictures"
PAPERS = "arXiv"       # papers belong on the Papers page, so Latest neither collects nor shows them
MEDIUM = "Medium"      # Medium posts fill the inbox with explainers, so Latest neither collects nor shows them
OTHER = re.compile(r"[\u0400-\u04FF\u0600-\u06FF\u0900-\u097F\u3040-\u30FF\u3400-\u9FFF\uAC00-\uD7AF]")
WORD = re.compile(r"\bJEPA\b|joint[- ]embedding predictive", re.I)
LIMIT = 25             # words in a line
WINDOW = 30            # days; the page shows every approved item in that window
VIEWS_FLOOR = 1000     # YouTube videos and X posts below this stay out
VIEWS_IN_NOTE = re.compile(r"([\d,]+)\s+views", re.I)
MANY = ("X", "YouTube")        # sites where each post stands alone; every other source gets one item
HOSTS = ("github.com", "gitlab.com", "huggingface.co")         # here each account is its own source
INTRO = re.compile(r"\bexplain(?:ed|er|ing)\b|\bwhat(?:'s|’s| is| are)\b.{0,30}\bJEPA\b|\bintro(?:duction)?\b|\bbeginners?\b|\b(?:complete|ultimate|full) guide\b"
                   r"|\bin (?:under )?\d+ (?:min|sec)|\bcrash course\b|\btutorial\b|\bmade simple\b|\bsimply\b|\beverything you need\b", re.I)
ENGLISH = {"the", "and", "of", "to", "is", "that", "with", "this", "for", "it"}
FOREIGN = {"le", "la", "les", "des", "du", "une", "est", "et", "el", "los", "las", "del", "que", "para", "por", "der", "die", "das", "und", "ist", "il", "di", "che", "são", "não", "uma"}
SOLVED = re.compile(r"\bsolv(?:e|ed|es|ing)\b|\bcracked\b|junhan sun", re.I)
SOURCES = {"x.com": "X", "twitter.com": "X", "linkedin.com": "LinkedIn", "reddit.com": "Reddit", "arxiv.org": "arXiv",
           "news.ycombinator.com": "Hacker News", "youtube.com": "YouTube", "youtu.be": "YouTube", "medium.com": "Medium", "dev.to": "dev.to", "github.com": "GitHub",
           "gitlab.com": "GitLab", "huggingface.co": "Hugging Face", "turingpost.com": "Turing Post", "turingpost.substack.com": "Turing Post"}


def load():
    return json.loads(INBOX.read_text(encoding="utf-8")) if INBOX.exists() else {"collected": "", "items": []}


def save(box):
    box["items"].sort(key=lambda i: (i["date"], i["id"]), reverse=True)
    INBOX.write_text(json.dumps(box, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def source_of(url):
    host = urllib.parse.urlsplit(url).netloc.lower()
    return next((name for site, name in SOURCES.items() if host == site or host.endswith("." + site)), host[4:] if host.startswith("www.") else host)


def item(url, day, title, note="", talk=""):
    """`note` helps whoever drafts the line. It is never shown on the site."""
    require(url.startswith("https://") or url.startswith("http://"), f"not a web link: {url}")
    post = re.search(r"(?:x|twitter)\.com/[^/]+/status/(\d+)", url)
    name = f"x-{post[1]}" if post else hashlib.sha256(url.split("#")[0].rstrip("/").encode()).hexdigest()[:10]
    return {"id": name, "date": day, "source": source_of(url), "url": url, "title": " ".join(title.split()), "note": " ".join(note.split())[:600],
            "discussion": talk, "line": "", "approved": False}


def digest(i):
    shown = [i[k] for k in ("id", "date", "source", "url", "discussion", "line")]
    return hashlib.sha256(json.dumps(shown, ensure_ascii=False).encode()).hexdigest()[:16]


def problems(i):
    """Why an item cannot be shown. Empty when it can."""
    out = []
    if not i["line"].strip():
        out.append("no line yet")
    if len(i["line"].split()) > LIMIT:
        out.append(f"line is over {LIMIT} words")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", i["date"]) or i["date"] > date.today().isoformat():
        out.append("needs a real date")
    if not i["url"].startswith("https://"):
        out.append("needs an https link")
    return out


def approved_news(box=None):
    """Newest first. The only items any page may show."""
    return [i for i in (box or load())["items"] if i["source"] not in (PAPERS, MEDIUM) and i["approved"] == digest(i) and not problems(i)]


def publisher(i):
    """Who an item comes from. A project's github.io page and its GitHub account count as one source."""
    parts = urllib.parse.urlsplit(i["url"].lower())
    host, account = parts.netloc.removeprefix("www."), parts.path.strip("/").split("/")[0]
    if host.endswith(".github.io"):
        return "github.com/" + host[:-len(".github.io")]
    return f"{host}/{account}" if host in HOSTS else i["source"].lower()


def recent(items, today=None):
    since = ((today or date.today()) - timedelta(days=WINDOW)).isoformat()
    return [i for i in items if i["date"] >= since]


def latest(box=None, today=None):
    """What Latest shows: every approved item from the last 30 days, newest first, the newest per source."""
    out, used = [], set()
    for i in sorted(recent(approved_news(box), today), key=lambda i: (i["date"], i["id"]), reverse=True):
        if i["source"] not in MANY:
            if publisher(i) in used:
                continue
            used.add(publisher(i))
        out.append(i)
    return out


def views_of(note):
    found = VIEWS_IN_NOTE.search(note or "")
    return int(found[1].replace(",", "")) if found else 0


def enough_views(i):
    """YouTube and X stay out until the note records at least 1,000 views."""
    return i["source"] not in MANY or views_of(i.get("note")) >= VIEWS_FLOOR


def youtube_views(watch):
    try:
        return int((watch.get("videoDetails") or {}).get("viewCount") or 0)
    except (TypeError, ValueError):
        return 0


def x_views(url):
    post = re.search(r"(?:x|twitter)\.com/[^/]+/status/(\d+)", url)
    if not post:
        return 0
    try:
        tweet = json.loads(page_text(f"https://api.fxtwitter.com/i/status/{post[1]}"))["tweet"]
        return int(tweet["views"])
    except (OSError, ValueError, KeyError, TypeError):
        return 0


def candidates(box, today=None):
    """Recent items still waiting for the owner."""
    return [i for i in recent(box["items"], today)
            if i["source"] not in (PAPERS, MEDIUM) and i["approved"] != digest(i) and not i.get("skipped")
            and not INTRO.search(i["title"]) and enough_views(i)]


def flags(i, shown):
    """What the owner should know before approving."""
    out = []
    if SOLVED.search(f'{i["title"]} {i["line"]}'):
        out.append("about the “solved JEPA” story")
    if INTRO.search(i["title"]):
        out.append("may be an introduction")
    if i["source"] not in MANY and publisher(i) in {publisher(s) for s in shown if s["source"] not in MANY}:
        out.append("same source as a listed item; only the newer one shows")
    return out


# ---- Free sources ----------------------------------------------------------

def hacker_news(since):
    start = int(datetime.fromisoformat(since).replace(tzinfo=timezone.utc).timestamp())
    page = get("https://hn.algolia.com/api/v1/search_by_date?" + urllib.parse.urlencode({
        "query": "JEPA", "tags": "story", "typoTolerance": "false", "hitsPerPage": 100, "numericFilters": f"created_at_i>{start}"}))
    for hit in page["hits"]:
        text = " ".join(filter(None, (hit.get("title"), hit.get("url"), hit.get("story_text"))))
        if not WORD.search(text):       # the index also returns loose matches
            continue
        talk = f'https://news.ycombinator.com/item?id={hit["objectID"]}'
        yield item(hit.get("url") or talk, hit["created_at"][:10], hit["title"],
                   f'{hit.get("points") or 0} points, {hit.get("num_comments") or 0} comments. {hit.get("story_text") or ""}', talk)


def page_bytes(url):
    """A public page, feed or picture. YouTube and some publishers answer only a browser."""
    agent = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)" if any(host in url for host in ("youtube.com", "ytimg.com", "medium.com", "itnext.io", "miro.medium.com")) else "jepaandbeyond/1.0"
    request = urllib.request.Request(url, headers={"User-Agent": agent, "Accept-Language": "en-US,en"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read(), response.headers.get_content_type(), response.geturl()


def page_text(url):
    """A public page or feed as text. YouTube serves its normal page only to a browser."""
    return page_bytes(url)[0].decode("utf-8", "replace")


def plain(markup):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup or "")).split())


def feed(text, since):
    """(link, day, title, summary) for each recent RSS entry about JEPA."""
    for entry in ElementTree.fromstring(text).iter("item"):
        title, summary = plain(entry.findtext("title")), plain(entry.findtext("description"))
        day = parsedate_to_datetime(entry.findtext("pubDate")).date().isoformat()
        if day >= since and WORD.search(f"{title} {summary}"):
            yield entry.findtext("link").strip(), day, title, summary


def dev_to(since):
    for post in get("https://dev.to/api/articles?tag=jepa&per_page=50"):
        if post["published_at"][:10] >= since and WORD.search(f'{post["title"]} {post["description"]}'):
            yield item(post["url"], post["published_at"][:10], post["title"], post["description"])


def news_sites(since):
    for query in ("JEPA", "V-JEPA", "LeJEPA"):
        for link, day, title, summary in feed(page_text("https://www.bing.com/news/search?" + urllib.parse.urlencode({"q": query, "format": "rss"})), since):
            target = urllib.parse.parse_qs(urllib.parse.urlsplit(link).query).get("url", [link])[0]       # skip the search redirect
            yield item(target, day, title, summary)


def google_news(since):
    """Newspapers and blogs from Google News. The article link stays on Google, which then opens the paper."""
    seen = set()
    for query in ("JEPA", "V-JEPA", "LeJEPA", "LeWorldModel"):
        try:
            entries = ElementTree.fromstring(page_text("https://news.google.com/rss/search?" + urllib.parse.urlencode(
                {"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"}))).iter("item")
        except (OSError, ElementTree.ParseError) as error:
            print("Google News failed:", query, type(error).__name__)
            continue
        for entry in entries:
            title, summary = plain(entry.findtext("title")), plain(entry.findtext("description"))
            day = parsedate_to_datetime(entry.findtext("pubDate")).date().isoformat()
            link = (entry.findtext("link") or "").strip()
            paper = ((entry.find("source").text if entry.find("source") is not None else "") or "Google News").strip()
            if day < since or not link.startswith("https://") or OTHER.search(title):
                continue
            if not re.search(r"JEPA|LeCun|world model|joint[- ]embedding", title, re.I):
                continue
            if re.search(r"\b(price today|market cap|stock|ticker|analyst insights)\b", title, re.I):
                continue
            found = item(link, day, title, summary)
            found["source"] = paper
            if found["id"] not in seen:
                seen.add(found["id"])
                yield found


def podcasts(since):
    """Podcast episodes from Apple's public search. No key."""
    try:
        page = get("https://itunes.apple.com/search?" + urllib.parse.urlencode(
            {"term": "JEPA", "media": "podcast", "entity": "podcastEpisode", "limit": 50}))
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("Podcasts failed:", type(error).__name__)
        return
    for episode in page.get("results") or []:
        title = episode.get("trackName") or ""
        about = episode.get("description") or episode.get("shortDescription") or ""
        day = (episode.get("releaseDate") or "")[:10]
        link = episode.get("trackViewUrl") or ""
        if day >= since and link.startswith("https://") and not OTHER.search(title) and WORD.search(f"{title} {about}"):
            yield item(link, day, title, f'{episode.get("collectionName") or "Podcast"}. {about}')


def walk(node):
    queue = [node]
    while queue:
        item_ = queue.pop(0)
        yield item_
        if isinstance(item_, dict):
            queue.extend(item_.values())
        elif isinstance(item_, list):
            queue.extend(item_)


def videos(results):
    """Every video on a YouTube results page."""
    found = re.search(r"var ytInitialData = (\{.*?\});</script>", results, re.S)
    require(found, "YouTube changed its results page")
    return [node["videoRenderer"] for node in walk(json.loads(found.group(1))) if isinstance(node, dict) and "videoRenderer" in node]


def continuation(node):
    for item_ in walk(node):
        if isinstance(item_, dict) and isinstance(item_.get("continuationCommand"), dict) and item_["continuationCommand"].get("token"):
            return item_["continuationCommand"]["token"]
    return ""


def youtube_search(words, since, pages=3):
    """First results pages for one query, dated from the rolling start, not the calendar month."""
    html = page_text("https://www.youtube.com/results?" + urllib.parse.urlencode({"search_query": f"{words} after:{since}"}))
    found = re.search(r"var ytInitialData = (\{.*?\});</script>", html, re.S)
    require(found, "YouTube changed its results page")
    data = json.loads(found.group(1))
    yield from (node["videoRenderer"] for node in walk(data) if isinstance(node, dict) and "videoRenderer" in node)
    token = continuation(data)
    key = re.search(r'"INNERTUBE_API_KEY":"([^"]+)"', html)
    version = re.search(r'"INNERTUBE_CLIENT_VERSION":"([^"]+)"', html)
    for _ in range(pages - 1):
        if not token or not key:
            return
        body = json.dumps({"context": {"client": {"clientName": "WEB", "clientVersion": version.group(1) if version else "2.20261222.00.00"}},
                           "continuation": token}).encode()
        request = urllib.request.Request(f"https://www.youtube.com/youtubei/v1/search?key={key.group(1)}", data=body,
                                         headers={"User-Agent": "Mozilla/5.0", "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read())
        yield from (node["videoRenderer"] for node in walk(data) if isinstance(node, dict) and "videoRenderer" in node)
        token = continuation(data)


def player(html):
    found = re.search(r"ytInitialPlayerResponse\s*=\s*(\{.*?\});(?:var|</script>)", html, re.S)
    require(found, "YouTube changed its watch page")
    return json.loads(found.group(1))


def english_video(title, watch):
    """True when the spoken language is English. Auto-translated captions do not count."""
    if OTHER.search(title or ""):
        return False
    details = watch.get("videoDetails") or {}
    about = details.get("shortDescription") or ""
    words = re.findall(r"[^\W\d_]+", about.lower())
    if OTHER.search(about) or sum(w in FOREIGN for w in words) > sum(w in ENGLISH for w in words):       # YouTube translates titles, not descriptions
        return False
    formats = (watch.get("streamingData") or {}).get("adaptiveFormats") or []
    original = next(((fmt.get("audioTrack") or {}) for fmt in formats if (fmt.get("audioTrack") or {}).get("audioIsDefault")), None)
    if original:
        code = (original.get("id") or "").split(".")[0].lower()
        name = (original.get("displayName") or "").lower()
        return code.startswith("en") or "english" in name
    tracks = (((watch.get("captions") or {}).get("playerCaptionsTracklistRenderer") or {}).get("captionTracks") or [])
    spoken = sorted({(track.get("languageCode") or "").lower() for track in tracks if track.get("kind") == "asr"})
    if len(spoken) == 1:
        return spoken[0].startswith("en")
    uploaded = [(track.get("languageCode") or "").lower() for track in tracks if track.get("kind") != "asr"]
    if uploaded:
        return uploaded[0].startswith("en")
    return True


SEARCHES = ("JEPA", "JEPA world model", "Yann LeCun JEPA", "V-JEPA 2", "LeJEPA", "LeWorldModel", "JEPA robotics", "JEPA vs LLM", "JEPA interview")
CHANNELS = {"Turing Post TV": "UC5M-w62kRmrD3-Saf-qGTug", "AIM Network": "UCAlwrsgeJavG1vw9qSFOUmA", "Chronex": "UCnbeFgQUUZEFRgFuEuVEHxQ",
            "Naveen Bhutani": "UCtEmK8YRuLIkIcAZh957S5w", "RealGround Lab": "UCHOUVhlQpTwjYvqcBBgAe2g", "The Brain Prism": "UCyrGFqCbt6-mqCfcVRAG2pQ"}


def youtube(since):
    """English videos from the last month. The results give only "3 days ago", so the exact day comes from each video's page."""
    seen, broken = set(), 0
    for words in SEARCHES:
        try:
            results = list(youtube_search(words, since))
        except (OSError, ValueError) as error:
            broken += 1
            print("YouTube search failed:", words, type(error).__name__)
            continue
        for video in results:
            title = "".join(run["text"] for run in video["title"]["runs"])
            if video["videoId"] in seen or not re.search(r"JEPA|LeCun|world model|joint[- ]embedding|robot", title, re.I) or OTHER.search(title):
                continue
            seen.add(video["videoId"])
            url = f'https://www.youtube.com/watch?v={video["videoId"]}'
            try:
                watch = player(page_text(url))
            except (OSError, ValueError):
                continue
            about = (watch.get("videoDetails") or {}).get("shortDescription") or ""
            day = ((watch.get("microformat") or {}).get("playerMicroformatRenderer") or {}).get("publishDate", "")[:10]
            views = youtube_views(watch)
            if day >= since and views >= VIEWS_FLOOR and WORD.search(f"{title} {about}") and english_video(title, watch):
                channel = "".join(run["text"] for run in video.get("ownerText", {}).get("runs", []))
                yield item(url, day, title, f"Video by {channel}. {views} views. {about}")
    yield from channel_videos(since, seen)       # known channels, even when search still answers


def channel_videos(since, seen=None):
    """Recent videos from channels we already know, from their public feeds."""
    atom, media = "{http://www.w3.org/2005/Atom}", "{http://search.yahoo.com/mrss/}"
    seen = seen if seen is not None else set()
    for name, channel in CHANNELS.items():
        try:
            entries = ElementTree.fromstring(page_text(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel}")).iter(atom + "entry")
        except (OSError, ElementTree.ParseError) as error:
            print("no feed for", name, type(error).__name__)
            continue
        for entry in entries:
            title, about = entry.findtext(atom + "title") or "", next(entry.iter(media + "description")).text or ""
            day = (entry.findtext(atom + "published") or "")[:10]
            url = entry.find(atom + "link").get("href")
            video_id = (re.search(r"(?:v=|youtu\.be/)([\w-]{11})", url) or [None, ""])[1]
            if video_id in seen or day < since or not WORD.search(f"{title} {about}"):
                continue
            try:
                watch = player(page_text(url))
            except (OSError, ValueError):
                continue
            views = youtube_views(watch)
            if views >= VIEWS_FLOOR and english_video(title, watch):
                seen.add(video_id)
                yield item(url, day, title, f"Video by {name}. {views} views. {about}")


NEWSLETTERS = ("https://www.turingpost.com/feed", "https://turingpost.substack.com/feed",
               "https://importai.substack.com/feed", "https://jack-clark.net/feed/")


def turing_post(since):
    for address in NEWSLETTERS:
        try:
            entries = list(feed(page_text(address), since))
        except (OSError, ElementTree.ParseError, TypeError, ValueError) as error:
            print("newsletter failed:", address, type(error).__name__)
            continue
        for link, day, title, summary in entries:
            yield item(link, day, title, summary)


def github(since):
    """New projects named after JEPA that people have starred."""
    request = urllib.request.Request("https://api.github.com/search/repositories?" + urllib.parse.urlencode(
        {"q": f"jepa in:name,description created:>={since}", "sort": "stars", "per_page": 30}), headers={"User-Agent": "jepaandbeyond/1.0"})
    if os.environ.get("GITHUB_TOKEN"):       # the daily job's own token allows more searches
        request.add_header("Authorization", f'Bearer {os.environ["GITHUB_TOKEN"]}')
    with urllib.request.urlopen(request, timeout=30) as response:
        page = json.loads(response.read())
    for repo in page["items"]:
        if repo["stargazers_count"] >= 25:
            yield item(repo["html_url"], repo["created_at"][:10], repo["full_name"], f'{repo["stargazers_count"]} stars. {repo["description"] or ""}')


def hugging_face(since):
    for model in get("https://huggingface.co/api/models?search=jepa&sort=likes&direction=-1&limit=100&full=true"):
        if (model.get("createdAt") or "")[:10] >= since and model.get("likes", 0) >= 5:
            yield item(f'https://huggingface.co/{model["id"]}', model["createdAt"][:10], model["id"], f'Model, {model["likes"]} likes.')


WATCH = ("ylecun", "randall_balestriero")


def tweet_day(tweet):
    raw = tweet.get("created_at") or tweet.get("createdAt") or ""
    if isinstance(raw, (int, float)):
        return datetime.fromtimestamp(raw, timezone.utc).date().isoformat()
    text = str(raw)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", text):
        return text[:10]
    try:
        return parsedate_to_datetime(text).date().isoformat()
    except (TypeError, ValueError, IndexError):
        return ""


def watched_posts(since):
    """Recent posts from the watched X accounts. A timeline that cannot be read is logged and skipped."""
    for handle in WATCH:
        try:
            page = page_text(f"https://syndication.twitter.com/srv/timeline-profile/screen-name/{handle}")
        except OSError as error:
            print("no timeline for", handle, type(error).__name__)
            continue
        ids = []
        for post in re.findall(rf"(?:x|twitter)\.com/{re.escape(handle)}/status/(\d+)", page, re.I):
            if post not in ids:
                ids.append(post)
        if not ids:
            print("no timeline for", handle)
            continue
        for post in ids:
            try:
                tweet = json.loads(page_text(f"https://api.fxtwitter.com/i/status/{post}"))["tweet"]
                views = int(tweet["views"])
                text = tweet.get("text") or ""
                day = tweet_day(tweet)
            except (OSError, ValueError, KeyError, TypeError):
                continue
            if day >= since and views >= VIEWS_FLOOR and WORD.search(text):
                yield item(f"https://x.com/{handle}/status/{post}", day, f"Post by {handle}", f"{views} views. {text}")


# Reddit's public search refuses scripts, and LinkedIn has none, so those links are added by hand.
# Medium is left out: its tag feed fills the inbox faster than the drafts can be read.
FEEDS = (("Hacker News", hacker_news), ("YouTube", youtube), ("dev.to", dev_to), ("News sites", news_sites),
         ("Google News", google_news), ("Podcasts", podcasts), ("Newsletters", turing_post),
         ("Watched X", watched_posts), ("GitHub", github), ("Hugging Face", hugging_face))


# ---- Views and likes for the two posts on Home -----------------------------

def load_views():
    return json.loads(VIEWS.read_text(encoding="utf-8")) if VIEWS.exists() else {}


def refresh_views():
    """Counts live in their own file, so a new count never touches the checked quotes.
    A post that cannot be read keeps its last count and the day it was read."""
    counts, claim = load_views(), json.loads((ROOT / "claim.json").read_text(encoding="utf-8"))
    posts = [claim["post"]["id"], claim["reply"]["id"]]
    for post in posts:
        try:
            tweet = json.loads(page_text(f"https://api.fxtwitter.com/i/status/{post}"))["tweet"]
            views, likes = int(tweet["views"]), int(tweet["likes"])
            replies, reposts = int(tweet.get("replies") or 0), int(tweet.get("retweets") or 0)
            bookmarks = int(tweet.get("bookmarks") or 0)
            avatar = ((tweet.get("author") or {}).get("avatar_url") or "")
        except (OSError, ValueError, KeyError, TypeError) as error:
            print("no counts for", post, type(error).__name__)
            continue
        counts[post] = {"views": views, "likes": likes, "replies": replies, "reposts": reposts,
                        "bookmarks": bookmarks, "read": date.today().isoformat()}
        if avatar.startswith("https://"):
            save_avatar(post, avatar)
    counts = {post: counts[post] for post in posts if post in counts}
    VIEWS.write_text(json.dumps(counts, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(len(counts), "posts counted")


# ---- A preview picture for each approved item ------------------------------

class Preview(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.image = ""
        self.images = []

    def handle_starttag(self, tag, attrs):
        got = dict(attrs)
        if tag == "meta" and got.get("content") and (got.get("property") in ("og:image", "og:image:url") or got.get("name") in ("twitter:image", "twitter:image:src")):
            self.image = self.image or got["content"]
        if tag == "img" and got.get("src") and not re.search(r"icon|favicon|logo-icon", got["src"], re.I):
            self.images.append(got["src"])


def preview_urls(item):
    """The source's own preview pictures, best first."""
    if item["source"] == "YouTube":
        found = re.search(r"(?:v=|youtu\.be/)([\w-]{11})", item["url"])
        return [f"https://i.ytimg.com/vi/{found[1]}/{size}.jpg" for size in ("maxresdefault", "hqdefault")] if found else []
    page = Preview()
    page.feed(page_text(item["url"]))
    chosen = page.image or next((src for src in page.images if "logo-display" in src), "") or (page.images[0] if page.images else "")
    return [urllib.parse.urljoin(item["url"], chosen)] if chosen else []


def save_picture(item):
    """Write pictures/ID.jpg. A missing picture leaves the row with its icon only."""
    from PIL import Image
    try:
        urls = preview_urls(item)
    except (OSError, ValueError) as error:
        print("no picture for", item["id"], type(error).__name__)
        return False
    for url in urls:
        try:
            image = Image.open(io.BytesIO(page_bytes(url)[0])).convert("RGBA")
            image.thumbnail((640, 640))
            sheet = Image.new("RGB", image.size, "white")
            sheet.paste(image, mask=image.getchannel("A"))
            sheet.save(PICTURES / f'{item["id"]}.jpg', quality=82)
            return True
        except (OSError, ValueError) as error:
            print("no picture for", item["id"], type(error).__name__)
    return False


def save_avatar(post, url):
    """Keep a local copy of the account picture, so the Home card does not load it from X."""
    from PIL import Image
    PICTURES.mkdir(exist_ok=True)
    try:
        image = Image.open(io.BytesIO(page_bytes(url)[0])).convert("RGB")
        image.thumbnail((96, 96))
        image.save(PICTURES / f"avatar-{post}.jpg", quality=86)
        return True
    except (OSError, ValueError) as error:
        print("no avatar for", post, type(error).__name__)
        return False


def save_post_avatar(item):
    """Save the X account photo for a Latest post. A missing photo leaves the X mark."""
    post = item["url"].rstrip("/").split("/")[-1]
    if (PICTURES / f"avatar-{post}.jpg").exists():
        return True
    try:
        tweet = json.loads(page_text(f"https://api.fxtwitter.com/i/status/{post}"))["tweet"]
        avatar = ((tweet.get("author") or {}).get("avatar_url") or "")
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("no avatar for", post, type(error).__name__)
        return False
    return bool(avatar.startswith("https://") and save_avatar(post, avatar))


def save_favicon(item):
    """Save the site's own icon, so Latest does not load it from that site."""
    from PIL import Image
    name = news_page.icon_file(item)
    if not name:
        return False
    path = PICTURES / name
    if path.exists():
        return True
    host = urllib.parse.urlsplit(item["url"]).netloc
    urls = []
    try:
        page = page_text(item["url"])
        for tag in re.findall(r"<link\b[^>]*>", page, re.I):
            if re.search(r'rel=["\'][^"\']*icon', tag, re.I):
                href = re.search(r'href=["\']([^"\']+)', tag, re.I)
                if href:
                    urls.append(urllib.parse.urljoin(item["url"], href.group(1)))
    except (OSError, ValueError):
        pass
    urls += [f"https://{host}/favicon.ico", f"https://{host}/apple-touch-icon.png",
             f"https://icons.duckduckgo.com/ip3/{host}.ico"]
    for url in urls:
        try:
            image = Image.open(io.BytesIO(page_bytes(url)[0])).convert("RGBA")
            if image.width > image.height * 1.4:
                side = image.height
                image = image.crop((0, 0, side, side))
            image.thumbnail((64, 64))
            sheet = Image.new("RGB", image.size, "white")
            sheet.paste(image, mask=image.getchannel("A"))
            sheet.save(path, quality=86)
            return True
        except (OSError, ValueError):
            continue
    print("no icon for", host)
    return False


def refresh_pictures():
    """Videos and projects only: an article's photo usually belongs to someone else."""
    PICTURES.mkdir(exist_ok=True)
    shown = [i for i in latest() if has_picture(i)]
    posts = [i for i in latest() if i["source"] == "X" or "x.com/" in i["url"] or "twitter.com/" in i["url"]]
    icons = [i for i in latest() if news_page.icon_file(i)]
    names = {f'{i["id"]}.jpg' for i in shown} | {p.name for p in PICTURES.glob("avatar-*.jpg")} | {p.name for p in PICTURES.glob("icon-*.jpg")}
    for item in posts:
        names.add(f'avatar-{item["url"].rstrip("/").split("/")[-1]}.jpg')
    for item in icons:
        names.add(news_page.icon_file(item))
    for old in PICTURES.iterdir():
        if old.name not in names:
            old.unlink()
    print(sum((PICTURES / f'{i["id"]}.jpg').exists() or save_picture(i) for i in shown), "pictures")
    print(sum(save_post_avatar(i) for i in posts), "account photos")
    print(sum(save_favicon(i) for i in icons), "site icons")


def merge(box, fresh):
    """New items join the inbox. Existing ones keep their wording and approval."""
    known = {i["id"] for i in box["items"]}
    added = [i for i in fresh if i["source"] not in (PAPERS, MEDIUM) and i["id"] not in known and not known.add(i["id"])]
    box["items"] += added
    return added


def collect(days=WINDOW):
    box, since = load(), (date.today() - timedelta(days=days)).isoformat()
    for name, source in FEEDS:
        try:
            print(name, len(merge(box, [i for i in source(since) if not INTRO.search(i["title"])])), "new")
        except (OSError, ValueError, KeyError, TypeError, ElementTree.ParseError) as error:       # one broken source must not lose the others
            print(name, "failed:", error)
    box["collected"] = date.today().isoformat()
    save(box)
    refresh_views()


def add(url, day=""):
    title = note = ""
    if source_of(url) == MEDIUM:
        print("Medium is left out:", url)
        return
    if source_of(url) == "YouTube":
        watch = player(page_text(url))
        title = (watch.get("videoDetails") or {}).get("title") or ""
        if not english_video(title, watch):
            print("not an English video:", url)
            return
        views = youtube_views(watch)
        if views < VIEWS_FLOOR:
            print("under 1,000 views:", url)
            return
        note = f"{views} views. {(watch.get('videoDetails') or {}).get('shortDescription') or ''}"
    if source_of(url) == "X":
        try:        # X's public embed service, which needs no key
            post = get("https://publish.twitter.com/oembed?" + urllib.parse.urlencode({"url": url, "omit_script": "1", "dnt": "true"}))
            title, note = f'Post by {post["author_name"]}', re.sub(r"<[^>]+>", " ", post["html"])
        except OSError as error:
            print("X did not return the post:", error)
        views = x_views(url)
        if views < VIEWS_FLOOR:
            print("under 1,000 views:", url)
            return
        note = f"{views} views. {note}"
    box = load()
    new = merge(box, [item(url, day, title, note)])
    save(box)
    print("added" if new else "already there:", new[0]["id"] if new else url, "" if day else "(fill in its date)")


def show():
    box = load()
    shown = latest(box)
    for i in box["items"]:
        state = ("SHOWN" if i in shown else "skipped" if i.get("skipped") else "hidden" if i["approved"] == digest(i)
                 else "left out" if i["source"] in (PAPERS, MEDIUM) else "draft" if i["line"] else "new")
        notes = "" if i in shown else "".join(f" [{f}]" for f in flags(i, shown))
        print(f'{state:8s} {i["id"]:24s} {i["date"]} {i["source"]:12s} {i["line"] or i["title"]}{notes}')


# Items approved before approval times were recorded count as shown at this moment.
LAUNCH = "2026-12-31T00:00:00Z"


def mark_shown(i):
    """Approve an item. The first time it was shown is kept, and stays outside digest()."""
    i["approved"] = digest(i)
    i.setdefault("shown", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))


def approve(ids):
    box = load()
    by_id = {i["id"]: i for i in box["items"]}
    for name in ids:
        require(name in by_id, f"no item {name}")
        require(not problems(by_id[name]), f"{name}: {'; '.join(problems(by_id[name]))}")
        mark_shown(by_id[name])
    save(box)
    print(len(ids), "approved")


def skip(ids):
    box = load()
    for i in box["items"]:
        if i["id"] in ids:
            i["skipped"], i["approved"] = True, False
    save(box)


def main(argv):
    command, *rest = argv or [""]
    if command == "collect":
        collect(int(rest[0]) if rest else WINDOW)
    elif command == "views":
        refresh_views()
    elif command == "pictures":
        refresh_pictures()
    elif command == "add":
        add(*rest)
    elif command == "list":
        show()
    elif command == "approve" and rest:
        approve(rest)
    elif command == "skip" and rest:
        skip(rest)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
