# JEPA and Beyond

What JEPA papers found, and where they disagree.

**[Open the site](https://uriyeobi.github.io/jepaandbeyond/)**

Follow it in a feed reader: [Latest](https://uriyeobi.github.io/jepaandbeyond/feed.xml) and [new papers](https://uriyeobi.github.io/jepaandbeyond/papers.xml).

JEPA (Joint-Embedding Predictive Architecture) trains a model to predict the meaning of what is missing, not its pixels or words. This site does three things:

- **Home** takes the claim "I've completely solved JEPA" and asks: solved what? Six open problems, with papers on each side and exact quotes. There is also a guessing game made from real experiments.
- **Papers** is a searchable catalogue of papers about JEPA.
- **Latest** holds up to 30 posts, videos, projects and articles from the last 30 days.

**AI read these papers, not people.** Check the quotes before you rely on anything here. [How this was made](https://uriyeobi.github.io/jepaandbeyond/methods.html) says how it was done and where the readers disagreed.

**Scope:** papers about JEPA itself. General self-supervised learning and world models are out.

Found a mistake? [Open an issue](https://github.com/uriyeobi/jepaandbeyond/issues/new) with the paper ID and the passage.

## Run it locally

Python 3.9 or later. The build needs no packages, keys or network.

```sh
python3 -B pilot/build_site.py
python3 -B -m http.server 8765 --bind 127.0.0.1 --directory pilot/preview
```

The tests need `beautifulsoup4` and `pillow`:

```sh
python3 -B -m unittest discover -s pilot
```

## How it stays current

[`daily.yml`](.github/workflows/daily.yml) runs once a day and on every push to `main`. It looks for new items in free sources, runs the tests and publishes the site. It calls no AI model. New items wait in a GitHub issue until the owner ticks them.

The same job searches arXiv for new papers. They wait in a second issue until the owner adds or skips each one. Semantic Scholar and OpenAlex are still searched by hand.

## Where things are

- `pilot/`: the site, its records and its tests. Start with [`pilot/README.md`](pilot/README.md).
- `data/`, `pipeline/`, `site/`, `build_site.py`: the first version of this site, no longer used.

## License

MIT for the code, see [LICENSE](LICENSE). Quotes, abstracts and preview pictures belong to their authors.
