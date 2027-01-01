# JEPA and Beyond: the site

From the repository root, with Python 3.9+ (`beautifulsoup4` and `pillow` for the tests, pictures and optional capture):

```sh
python3 -B -m unittest discover -s pilot -v
python3 -B pilot/build_site.py
python3 -B -m http.server 8765 --bind 127.0.0.1 --directory pilot/preview
```

Open the [front page](http://127.0.0.1:8765/),
[Latest](http://127.0.0.1:8765/news.html),
[Papers](http://127.0.0.1:8765/papers.html),
[How this was made](http://127.0.0.1:8765/methods.html) (footer link),
[one disagreement](http://127.0.0.1:8765/index.html#collapse) or
[a shared filter](http://127.0.0.1:8765/papers.html?published=workshop).
Stop the server with Ctrl+C.
Serve `pilot/preview/`, not the repository.
The build and tests need no network or credentials. The browser requests Google
Fonts with no referrer; system fonts work offline. Nothing is loaded from X. Source links go to arXiv.
There are no analytics and no model calls. `.github/workflows/daily.yml` updates Latest and publishes.
Papers open in the catalogue (`papers.html?paper=ID`); old `paper/ID.html` and
`index.html?paper=ID` URLs redirect there. `playground.html` opens the front page. The Landscape, Explorer, Questions and
Guide pages were removed on 28 December 2026 without redirects. Their code is in
`research/archive/2026-12-28-old-pages/`, and the Playground’s in
`research/archive/2026-12-29-town-toy/`.

Each page has its own file: `front_page.py`, `papers_page.py`, `news_page.py` and
`methods_page.py`. `layout.py` holds the shared header and footer, `plain_text.py`
cleans up LaTeX for display, and `build_site.py` loads the records and puts it together.

## Front page

“Solved what?” answers Junhan Sun’s post “I’ve completely solved JEPA.” The post comes
first, then eight problems from the settled measured results, then the guess game, then This week.
Each side of a problem shows a few papers first; the rest are listed under the problem.
The one sentence on each problem lives in `questions.json`.

- `claim.json` holds the two posts, not the short answers. `front_page.py`
  writes the page and `assets/front.js` runs the problem picker.
- **Any change to `claim.json` except the headline needs a new `jepa-auditor` check.**
  The build stops until `review.revision` matches; the error prints the new value.
  Never update it without a real check.
- The post and LeCun’s reply are our own frames, laid out like X’s, with the account picture and the reply, repost, like, bookmark and view counts from `views.json`.
  X’s embed cannot show a view count. The pictures are saved locally, so the browser does not load them from X.
- The problems use settled results. Front papers and the one sentence need a `jepa-auditor` check.
  A held front paper stays off. A held sentence is omitted; the problem still shows.
  A question view is `index.html#collapse`.
- Be fair to him: quote exactly, with date and link, and never call the claim false.
  Review the page if he deletes the post or releases a solution.

## Latest

The page is called Latest; its address is still `news.html`. It shows every approved item from the last 30 days, newest first,
and one per source except X and YouTube. The window moves by itself at each build.

- `python3 -B pilot/news.py collect` searches Hacker News, YouTube across the last 30 days, known YouTube channels, Google News, Bing News, podcasts,
  newsletters, posts from Yann LeCun and Randall Balestriero, dev.to, GitHub and Hugging Face, adds new items to `news_inbox.json`, then refreshes the two post counts on Home.
  arXiv papers, Medium, videos that are not in English and introductions to JEPA are left out.
  YouTube videos and X posts need at least 1,000 views.
- `python3 -B pilot/news.py add URL DATE` adds a link from X, LinkedIn, Reddit or elsewhere; those can’t be searched for free.
  A YouTube or X link under 1,000 views is refused.
- The `jepa-news` agent opens a source and drafts one neutral line of at most 25 words. Without a line, the source’s own title is used.
- **Only the owner approves.** On GitHub, `latest_issue.py` lists what is waiting in an issue, and ticking a box approves that item.
  Locally, use `python3 -B pilot/news.py approve ID...`. Editing an approved item takes it off the page until it is approved again.
- `python3 -B pilot/news.py pictures` saves pictures for shown videos and projects, the account photo for each shown X post,
  and the site icon for other sources. Articles and news keep that icon, because their photos usually belong to someone else.

`views.json` holds views and likes for the two posts on Home and the day they were read, from FxTwitter (free, unofficial). It is
separate from `claim.json`, so refreshing a count needs no new check.

## Measured results (trial finished, full reading not started)

`RESULTS.md` is the rulebook. Two readers from different model families record what a paper measured,
with exact quotes and numbers. `results.py` checks every quote and number against the text, sorts results
by written rules, plants mistakes to test the auditor, and keeps disagreements off the site until they are
settled. The 40-paper trial used version 1 of the rules (commit `926e83a`):

- 79 results. Both readers found 52 of them and put 44 of those on the same side.
- The auditor caught all 15 planted mistakes and held none of the 29 genuine records. This is not an error rate:
  planted mistakes may be easier to spot than real ones, and all readers are AI.
- Version 2 fixes the gaps both readers reported. The trial papers will be read again under it.

## The catalogue behind the chart

Everything here is in `catalogue/` and is separate from the production data.

- `collect.py` searches arXiv, Semantic Scholar and OpenAlex (network, no keys), merges duplicates
  into `found.json`, and settles two readers’ screening in `screened.json`. Accepted papers that
  `arxiv.json` lacks go to `added.json`, so existing pinned versions never change. `uses.json` says what
  each paper is for: two readers, and a third when they differ. `SAME_WORK` in `collect.py` lists duplicates
  found by hand.
- `arxiv.json`: every arXiv record matching the saved query, with author
  comments and journal references. `catalogue.py` captures it (network).
- `LABELS.md`: the labelling rules. `readings.json`: every independent AI
  reading, with a quote and a reason. The second and third readers did not see
  earlier labels.
- `modalities.json`: evidence-based modality tags (form, use, quote, data
  source) from full text. `modality_readings.json` keeps every independent
  reading; `modality.py` packs, checks quotes and settles by majority.
- `python3 -B pilot/labels.py` rebuilds `labels.json` and `agreement.json` from
  the readings. A paper without a majority for inclusion is held.
- `venues.json`: curated venue tags with the statement each one rests on.
  `crossref.json` holds publisher records from `doi_records.py` (network).
  Pending submissions and repositories are rejected by the build.

To refresh, capture again, label the new records, then rebuild. The build stops
if any captured record lacks a label. Modality tags come from the full-text
relabelling. Role, main idea and model family stay in research records only.

## Design labels (20-paper pilot)

`catalogue/DESIGN.md` is rubric `jepa-design/3`. `design_ids.txt` lists the
sample. `design.py` packs evidence, checks quotes, settles dual readings and
writes `design.json` / `design_readings.json`. Short display names live in
`design_names.json`. No page uses these labels since the Playground was taken down.

## Question cards (15 papers)

`card_notes.json` holds one research question and 2–3 contribution bullets per
pinned paper, each with a verbatim abstract quote. Draft → independent
`jepa-auditor` review → `card_reviews.json` → `python3 -B pilot/evidence.py`.
Only cleared cards appear as Key idea & Contributions; everyone else shows the
authors’ abstract. Changing a source or draft invalidates the review fingerprint.
Turn repeated drafting mistakes into unit tests, not silent exceptions.

## Open questions and citations

`questions.json` holds the drafted questions: a summary, two to four sides, and
evidence with a verbatim quote per paper. `question_reviews.json` ties each
`jepa-auditor` verdict to the exact text, so any edit needs a new review.
`python3 -B pilot/questions.py` lists the commands: `search` and `around` read the
cached texts, `check` validates drafts, `revisions` prints review fingerprints,
and `citations` rebuilds `catalogue/citations.json` from the reference lists (research only; no page shows it).
A settled topic needs five papers on two sides, plus a cleared summary and cleared front papers.
Without `fulltext/`, quotes from outside the abstracts are not rechecked.

## The 15 reviewed papers

- `inventory.json` compares local `d5d0266` plus working changes, upstream
  `336986f`, and the deployed JSON by ID and field. Upstream and deployed
  agreed on 186 works. All 40 local IDs were present, leaving 146 absent
  locally. Five shared records had local enrichment only. No catalogue
  specified arXiv revisions, so matching IDs do not establish version parity.
  `inventory.py` is a separate, network-dependent refresh of this report.
- `sources/` pins 16 primary records to captured revisions. The V-JEPA 2
  byline correction is documented in its source. `capture.py` is optional,
  rate-limited and skips existing snapshots. Preserve reviewed snapshots
  before considering a new source revision.
- `screening.json` separates editorial decisions from the primary evidence.
  `submitted` is the first arXiv submission, `added` the original prototype
  acceptance date from `data/decisions.jsonl`, not a public release date.
  Months before intake month are labelled backfills. All seven December 2026
  submissions share a single bin. Sparse months do not establish inactivity.
- `reviews.json` records the independent AI assessment of the exact source and
  draft pairs. Eight seeds, five revised local drafts and two investigations
  cleared abstract-level review. `2612.13120` (vla-hip) remains on hold:
  listing a supported policy does not establish a JEPA contribution. Revisit
  only with a specific method or evaluation passage. The remaining catalogue
  has not been audited as part of this pilot.

- `guide.json` holds reviewed introductory statements. Only their search aliases
  are used now, by the Papers search. Each statement names its
  paper, section and a short passage. `guide_reviews.json` ties the audit
  verdict to the exact text and source version, so any edit needs a new review.
  `fulltext.py` (optional, network, `pypdf`) caches the pinned papers in the
  git-ignored `fulltext/`. Without that cache, passages from outside the
  abstracts are not rechecked; `evidence.py` prints how many were skipped.
- `talks.json` is a snapshot of the free talk catalogue on jepa.wiki (title,
  byline, duration, section, chapters). No page shows it at the moment.
  Refresh with `python3 -B pilot/fetch_talks.py` (network, owner-run).

## Review and handoff

Use the manual `screen-jepa` skill with the [scope rubric](../research/research-scope.md).
Run `python3 -B pilot/evidence.py` for validation and revision identifiers.
Have a separate read-only `jepa-auditor` context review the primary record
and the draft. Record its actual verdict, reason, identifier, date and revision.
Do not recycle a review after edits. The build checks decisions, literal
abstract excerpts, required fields and fingerprints before replacing the preview.
These checks catch mismatches, not semantic errors; they cannot prove independence,
validate a reported result or substitute for human judgment.

Run the [reader tasks](../research/objectives.md) with five readers, without
demonstrating the UI. Aim for four of five to explain the I-JEPA target in two
minutes, discover a relevant paper in one minute and return from its source
with the filters intact, and distinguish backfills from new submissions.
Record errors and timing separately from scientific corrections. Ask again
after a week. These are proposed tests, not reader results.


## Look and feel

- **Colours** are named once at the top of `assets/styles.css`: `--paper`, `--ink` (text), `--muted` (quiet text),
  `--line` (dividers), `--edge` (borders of controls), `--soft` (soft background), `--faint` (dots left out by a filter),
  `--action`, `--select` with `--on-select`, `--right`, `--wrong`, `--use-*` (one per use) and `--side-1` to `--side-4`
  (sides of a debate). `theme.py` maps chart groups to these names and lists the few exceptions. Tests check contrast.
- **Spacing and type:** `--s1` to `--s7` and `--t1` to `--t6`.
- **Buttons:** `class="btn"` is quiet, `btn main` is the main action, `aria-pressed="true"` marks a selected one,
  and several inside `<div class="switches">` form a switch.
- **Tags:** `class="tag"` plus `venue`, `use` (with `style="--c:…"`), `modality` or `new`.
  A tag that is a link (`<a class="tag arxiv">`) is drawn as a link.

## New papers each day

`daily_papers.py` searches arXiv for papers none of the catalogue files know and saves them in `catalogue/daily.json`.
On GitHub they wait in the issue "Papers: tick what to add". Nothing appears until the owner adds it, and a skipped paper never returns.
`arxiv.json` and `added.json` are never changed by this.

- `python3 -B pilot/daily_papers.py collect` runs the search by hand.
- `python3 -B pilot/daily_papers.py list` shows what is waiting.
- `python3 -B pilot/daily_papers.py add ID...` or `skip ID...` decides by hand. Then rebuild.

Added papers show under Others and Other until they are labelled. To label them, run
`python3 -B pilot/collect.py uses 96`, have two readers answer each pack in `catalogue/work/collect/uses/`
as `a-N.jsonl` and `b-N.jsonl` (`{"id": ..., "use": ...}`), then run `python3 -B pilot/collect.py settle-uses`.
Data types go in `catalogue/added_modalities.json`. If a later by-hand search puts the same paper in `added.json`,
that record is used and the date it was added is kept.

## New since the last visit

Approving a Latest item records `shown`, the UTC time it first went live. Papers use their `added` time.
`assets/visit.js` compares those times with one record in the visitor's browser (`jepa_visit`); nothing is sent anywhere.
A new visit starts after 30 minutes without activity. `papers.html?added=2026-12-23` lists papers added after launch from that day on.

## Feeds

`feeds.py` writes two Atom feeds during the build: `feed.xml` holds what Latest shows and `papers.xml` the 50 papers added most recently after launch.
Entry IDs start with `tag:uriyeobi.github.io,2026:`. Never change that, or readers will show every entry as new again.
`follow()` in `layout.py` and `assets/follow.js` make the Follow button.
