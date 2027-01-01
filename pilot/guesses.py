"""Guess-then-reveal cards for the front page.

The draw is random. The facts are not. Cards stay drafts until the owner approves the wording.
"""
import json
import random
from pathlib import Path

from evidence import ROOT, read, require, squash
from questions import records, text_of

GUESSES = ROOT / "guesses.json"
PROBLEMS = ("collapse", "prediction-error", "reconstruction", "scale", "language")
SEEN_KEY = "jepa-guess-seen"


def load():
    return read(GUESSES) if GUESSES.exists() else {"status": "draft", "cards": []}


def cards():
    return load().get("cards") or []


def check(deck=None, papers=None, texts=text_of):
    """Every card has a source, one correct answer, and a quote that is in the paper."""
    deck = cards() if deck is None else deck
    papers = records() if papers is None else papers
    require(len(deck) == 2 * len(PROBLEMS), f"need {2 * len(PROBLEMS)} cards, got {len(deck)}")
    ids, by_problem = [], {p: 0 for p in PROBLEMS}
    answers = []
    for card in deck:
        cid = card.get("id")
        require(cid and cid not in ids, f"bad card id {cid}")
        ids.append(cid)
        require(card.get("problem") in PROBLEMS, f"{cid}: unknown problem")
        by_problem[card["problem"]] += 1
        require(card.get("paper") in papers, f"{cid}: unknown paper")
        for field in ("setup", "ask", "result", "caveat", "quote", "section"):
            require(isinstance(card.get(field), str) and card[field].strip(), f"{cid}: missing {field}")
        choices = card.get("choices") or []
        require(len(choices) >= 3, f"{cid}: need at least three choices")
        choice_ids = [c["id"] for c in choices]
        require(len(choice_ids) == len(set(choice_ids)), f"{cid}: duplicate choice")
        require(card.get("answer") in choice_ids, f"{cid}: answer is not one of the choices")
        answers.append(card["answer"])
        full = texts(papers[card["paper"]])
        text = (full or "") + "\n" + papers[card["paper"]]["abstract"]
        require(20 <= len(card["quote"]) <= 420, f"{cid}: quote length")
        # The paper texts are not published, so a fresh copy of the repository cannot recheck quotes from them.
        require(not full or squash(card["quote"]) in squash(text), f"{cid}: quote not found in the paper")
        blob = " ".join(card[k] for k in ("setup", "ask")).lower()
        require(card["result"].lower() not in blob, f"{cid}: setup or ask reveals the result")
    require(all(n == 2 for n in by_problem.values()), f"need two cards per problem: {by_problem}")
    require(len(set(answers)) > 1, "every card has the same answer id")
    return deck


def draw(deck, seen, rng, pinned=None):
    """Pick a problem at random, then a card at random within it. A pinned id opens that card."""
    by_id = {c["id"]: c for c in deck}
    if pinned:
        require(pinned in by_id, f"no card {pinned}")
        return by_id[pinned]
    left = [c for c in deck if c["id"] not in seen]
    if not left:
        left = list(deck)
    problems = sorted({c["problem"] for c in left})
    problem = rng.choice(problems)
    pool = [c for c in left if c["problem"] == problem]
    return rng.choice(pool)


def full_pass(deck, rng):
    """One visit through the deck: every card once, then the next draw may repeat."""
    seen, order = [], []
    for _ in deck:
        card = draw(deck, seen, rng)
        require(card["id"] not in seen, f"{card['id']} repeated before the deck was exhausted")
        seen.append(card["id"])
        order.append(card["id"])
    require(sorted(order) == sorted(c["id"] for c in deck), "a full pass missed a card")
    return order


if __name__ == "__main__":
    check()
    print(len(cards()), "cards")
