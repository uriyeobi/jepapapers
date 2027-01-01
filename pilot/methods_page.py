"""How this was made."""
from html import escape as h
from urllib.parse import quote, urlencode

from evidence import ROOT, read
from layout import ISSUES, shell, when


def methods_page(papers, data):
    unlabeled = sum(bool(p.get("unlabeled")) for p in papers)
    chosen = [p for p in papers if p.get("chosen")]
    bare = sum(bool(p.get("unlabeled") and p.get("no_use")) for p in chosen)
    count = f'{len(chosen):,} {"paper" if len(chosen) == 1 else "papers"}'
    found = (f'found on arXiv, Semantic Scholar and OpenAlex. arXiv is searched daily, last on {when(data["daily"])}. '
             f'Semantic Scholar and OpenAlex were last searched on {when(data["searched"])}' if data.get("daily")
             else f'found on arXiv, Semantic Scholar and OpenAlex up to {when(data["searched"])}')
    who = "read and checked by AI, not by people."
    daily = ""
    if chosen:
        labels_now = ("They have no labels yet, so they are counted under Others for use and Other for data type." if bare == len(chosen)
                      else f"{bare:,} of them have no labels yet and are counted under Others for use and Other for data type.")
        daily = (f'<p id="daily-papers">{count} came from the daily arXiv search. The site’s owner chose them from the title and abstract, '
                 f'not two AI readers. {labels_now}</p>')
        who = (f"read and checked by AI, not by people, except for {count} from the daily arXiv search. "
               f"The site’s owner chose those from the title and abstract. {labels_now}")
    read_text = len(papers) - unlabeled
    uses = [v["votes"] for v in read(ROOT / "catalogue" / "uses.json").values() if len(v["votes"]) >= 2]
    same = sum(v[0] == v[1] for v in uses) / len(uses)
    screened = [v["readings"] for v in read(ROOT / "catalogue" / "screened.json")["papers"].values()]
    agreed = sum(a["decision"] == b["decision"] for a, b in screened)
    n, sample, hard = data["screened"], data["agreement"]["sample"], data["agreement"]["uncertain"]
    pct = lambda x: f"{(x[0] if isinstance(x, list) else x):.0%}"
    rows = "".join(f"<tr><th scope='row'>{label}</th><td>{pct(sample[k])}</td><td>{pct(hard[k])}</td></tr>" for k, label in (
        ("decision", "Include, exclude or hold"),
        ("modality_group", "Modality group, as charted"), ("modality_exact", "Exact set of modalities")))
    tagged = sum(bool(p["venue"]) for p in papers)
    design_low = min(part["exact"] for part in read(ROOT / "catalogue" / "design.json")["agreement"]["parts"].values())
    cards = sum(bool(p.get("question")) for p in papers)
    mod = data.get("modality_agreement") or {}
    def agree_text(key, label):
        a = mod.get(key) or {}
        return (f"{label}: two independent AI readers agreed on the charted modality group for "
                f"{a['group'][0]:.0%} of {a['papers']} papers (exact form sets: {a['primary_exact']:.0%}). ") if a.get("papers") else ""
    modality_note = agree_text("pilot", "Pilot") + agree_text("audit", "Full check")
    issue = ISSUES + "?" + urlencode({
        "title": "Correction: ",
        "body": "Paper (arXiv ID):\n\nDisputed wording or label:\n\nRelevant source passage:\n",
    }, quote_via=quote)
    return shell("How this was made", f"""<article id="methods"><h1>How this was made</h1>
<ul class="method-summary">
<li><b>What is counted:</b> {len(papers):,} papers about JEPA, {found}. This is the screened catalogue, not every paper that mentions JEPA.</li>
<li><b>Who read it:</b> {who}</li>
<li><b>How reliable it is:</b> dual-reader agreement is reported below; a third reader settles disagreements. All readers are AI and may share mistakes.</li>
<li><b>What is missing:</b> papers that never say JEPA in the title or abstract, and papers these three indexes don’t have.</li>
<li><b>Report an error:</b> <a href="{h(issue)}">open a GitHub issue ↗</a> with the paper ID, the disputed label and the source passage.</li>
</ul>
<details><summary>Full methods detail</summary>
<h2>What is counted</h2>
<p>First we searched arXiv for papers that mention JEPA in the title or abstract, on {when(data["captured"][:10])}, and found {data["total"]}. Of these, {n["include"]} are included, {n.get("exclude", 0)} were excluded because JEPA is incidental, and {n.get("hold", 0)} are on hold because the abstract does not settle it.</p>
<p>On {when(data["searched"])} we searched arXiv, Semantic Scholar and OpenAlex and screened {len(screened)} more. Two AI readers judged each one separately and agreed on {agreed}. The other {len(screened) - agreed} are on hold. The same work under two titles or DOIs is counted once where we noticed it.</p>
{daily}<p>Self-posted archive papers, such as those on Zenodo, ResearchGate, Figshare, OSF, PhilPapers and PhilSci-Archive, are left out. arXiv and ordinary preprint servers such as bioRxiv, SSRN and Research Square stay in. arXiv papers aren’t peer reviewed either.</p>
<p>Yann LeCun has mentioned more than 4,500 papers. That figure counts broader mentions. This site counts papers whose title or abstract makes JEPA the subject, after screening. The two numbers answer different questions. We are not expanding the catalogue toward 4,500.</p>
<p class="fine">Search used: <code>{h(data["query"])}</code></p>
<p>Each paper appears once, in the month it first appeared. If an index gives only a year, the paper is placed in January. The latest month is incomplete. More papers mentioning JEPA means more activity, not better results.</p>
<h2>How papers are labelled</h2>
<p>{"Apart from the papers the owner chose, " if chosen else ""}AI readers screened papers from the title and abstract, and named the main use of each. Two of them agreed on the use of {same:.0%} of papers at first; a third settled the rest where it could. Use is one exclusive group: the main thing the work is for. Data type is multi-label: what the JEPA reads or predicts. A robot that learns from camera video is Robots and planning by use, and Video by data type. Data type was labelled separately from the full text, so far for {read_text} papers. The other {unlabeled} have not been labelled yet, so they are counted under Other. Role, main idea and model family stay in the research records but are not shown as reader filters. Public use labels are Robots and planning, Medicine and biology, Science and engineering, Vision and video, Theory and training, Language, Audio, and Others.</p>
<dl class="facts"><div><dt>Data type</dt><dd>The kind of data the JEPA encodes or predicts: image, video, text, audio, time series, 3D, structured, or other. Structured covers tables, graphs, molecules, and structured numerical states such as proprioception. A paper can have several forms; the plot legend and filters count it in each. Forms used only to condition the model, usually actions, are tagged separately and do not add a modality. Finer stored subtypes (table, graph or molecule, state vector) stay in the research records for later filters. Papers whose full text was unavailable keep an abstract-based label. “Theory / no data” means the paper names no kind of data.</dd></div></dl>
<h2>How reliable the labels are</h2>
<p>A second AI reader labelled {hard["papers"]} uncertain papers and {sample["papers"]} randomly chosen others without seeing the first labels. The table shows how often the two agreed before anything was corrected.</p>
<div class="table"><table><thead><tr><th scope="col">Label</th><th scope="col">Random {sample["papers"]}</th><th scope="col">Uncertain {hard["papers"]}</th></tr></thead><tbody>{rows}</tbody></table></div>
<p>A third reader settled the disagreements by majority. Papers without a majority on inclusion are on hold, and other unsettled labels are marked Unclear. The remaining papers had one reader. All readers are AI and may share the same mistakes.</p>
<p>Modality was then relabelled from the full text by readers working independently in pairs, with a verbatim quote stored for every tag. {modality_note}Unsettled forms were dropped rather than guessed. The chart shows eight public forms; tables, graphs, molecules and structured numerical states share the Structured chip, while Action stays a condition tag. Papers with more than one form count in each form on the plot legend and in the filters.</p>
<p>We also tried labelling how each model is built, on 20 papers. On one part of that rubric two AI readers agreed on {design_low:.0%} of labels, below our target of 85%, so those labels are not shown anywhere on the site.</p>
<h2>Venue tags</h2>
<p>{tagged} papers have a venue tag. Each rests on the authors’ arXiv comment, the arXiv journal reference or a Crossref publisher record. “Submitted to” and “under review” never earn a tag, and neither do repositories such as Zenodo. No tag means we found no venue, not that the paper is unpublished.</p>
<h2>Summaries</h2>
<p>{cards} papers have a research question and two or three contribution bullets, written from the pinned abstract and checked by a separate AI reviewer. The rest expand to the authors&rsquo; abstract. Papers open in the list; old paper-page links redirect there.</p>
<p>No result has been independently reproduced, so follow the source links before relying on a claim.</p>
<h2 id="front-page">The front page</h2>
<p>The post and reply on the front page are our own copies of the words, in a frame laid out like X’s. Your browser contacts X only if you open the link. The account pictures are saved on this site. Views, replies, reposts, likes and bookmarks are read through FxTwitter, a free public service; point at the view count to see the day it was read.</p>
<p>A separate AI reviewer checked the quotes and the short answers against their sources. We have not tested the method behind the claim. If the post is deleted or a solution is released, we will review the page.</p>
<h2 id="open-questions">Open questions</h2>
<p>The eight front-page topics come from settled measured results after the full reading. A paper enters a topic only if the reading recorded a result for that topic, the quote and numbers check out, and the two readers agreed or a third reader settled it. Held results stay off the page. Code assigns the side from the written rules. Each side shows a few papers first; a separate AI reviewer checked those front papers, the topic wording and the short answers. The rest are listed under the topic. For Planning, Compute, Supervised and Less data, a separate AI reviewer opened every paper with a result, and the ones that failed stay off the page. For Collapse, Pixels, Scale and Language, the papers beyond the front ones have not had that extra check. A held short answer is omitted; the topic still appears. A question appears only with at least five settled papers on at least two sides.</p>
<p>The papers listed are a selection, not a complete survey, and the number of papers on a side is not a vote. Quotes are exact except that formulas duplicated by arXiv’s web format are shown once.</p>
<h2 id="latest">Latest</h2>
<p>Latest holds every approved item from the last 30 days, newest first. They come from Hacker News, English-language YouTube, Google News, Bing News, podcasts, newsletters, posts from Yann LeCun and Randall Balestriero, GitHub, Hugging Face, Turing Post, dev.to and links added by hand. YouTube videos and X posts need at least 1,000 views. Each source gets one item, except YouTube and X. Introductions to JEPA and Medium posts are left out, and new papers are on the Papers page. Nothing appears until the site’s owner approves it. The line is drafted by AI or is the source’s own title. AI wrote the lines about videos from their titles and descriptions, without watching them.</p>
</details>
<h2 id="feeds">Feeds</h2>
<p>The <a href="feed.xml">Latest feed</a> lists the items on Latest with a link to each source, and the <a href="papers.xml">papers feed</a> lists the 50 papers added most recently since the daily search began, with their authors, the date each was first posted and links to read it.</p>
<h2 id="visits">Your visits</h2>
<p>To show what is new, your browser keeps the time of the newest item you have seen and of your last activity here; nothing is sent to us, and clearing this site’s data in your browser removes it.</p>
<h2>Corrections</h2>
<p><a href="{h(issue)}">Open a GitHub issue ↗</a> with the paper ID, the disputed wording or label and the relevant source passage.</p></article>""")
