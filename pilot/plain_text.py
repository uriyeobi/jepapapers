"""Display-time cleanup of LaTeX and repeated formulas. Stored text stays exact."""
import re

# Plain-text stand-ins for common LaTeX tokens shown on paper pages.
_TEX_TOKENS = (
    ("\\,", " "), ("\\;", " "), ("\\:", " "), ("\\ ", " "), ("\\quad", " "), ("\\qquad", " "),
    ("\\%", "%"), ("\\&", "&"), ("\\_", "_"), ("\\#", "#"), ("\\$", "$"),
    ("\\cdot", "·"), ("\\times", "×"), ("\\sim", "~"), ("\\approx", "≈"),
    ("\\leq", "≤"), ("\\geq", "≥"), ("\\ldots", "…"), ("\\dots", "…"),
    ("\\ell", "ℓ"), ("\\log", "log"), ("\\cosh", "cosh"), ("\\in", "∈"),
    ("\\mathbb{R}", "ℝ"), ("\\mathbb{N}", "ℕ"), ("\\varnothing", "∅"),
    ("\\theta", "θ"), ("\\phi", "φ"), ("\\varphi", "φ"), ("\\psi", "ψ"),
    ("\\mu", "μ"), ("\\pi", "π"), ("\\Sigma", "Σ"), ("\\sigma", "σ"),
)
_TEX_WRAP = re.compile(
    r"\\(?:textbf|textit|emph|mathrm|mathbf|mathsf|mathcal|bm|bf|it|em|hat|bar|underline|url|href)"
    r"(?:\[[^\]]*\])?\{([^{}]*)\}")
_TEX_CMD = re.compile(r"\\[a-zA-Z]+\*?")
_TEX_SUPER = {"0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
              "+": "⁺", "-": "⁻", "n": "ⁿ"}
_TEX_MATH = re.compile(r"\$([^$]*)\$")
_TEX_BRACES = re.compile(r"[{}]")


def detex(text):
    """Turn common arXiv LaTeX into readable plain text for display. Wording stays intact."""
    if not text:
        return text
    out = text
    for _ in range(8):
        prev = out
        for tex, plain in _TEX_TOKENS:
            out = out.replace(tex, plain)
        out = re.sub(r"\\href\{[^{}]*\}\{([^{}]*)\}", r"\1", out)
        out = re.sub(r"\\(?:cite|citep|ref)\{[^{}]*\}", "", out)
        out = _TEX_WRAP.sub(r"\1", out)
        out = _TEX_MATH.sub(lambda m: _detex_math(m.group(1)), out)
        if out == prev:
            break
    out = _TEX_CMD.sub("", out)
    out = _TEX_BRACES.sub("", out)
    out = out.replace("$", "")
    return re.sub(r" {2,}", " ", out).strip() if out != text else out


def _detex_math(inner):
    """Simplify the inside of a $...$ span: superscripts, then nested tokens."""
    body = inner
    for tex, plain in _TEX_TOKENS:
        body = body.replace(tex, plain)
    body = _TEX_WRAP.sub(r"\1", body)
    body = re.sub(r"\^\{([0-9n+-]+)\}", lambda m: "".join(_TEX_SUPER.get(c, c) for c in m.group(1)), body)
    body = re.sub(r"\^([0-9n+-])", lambda m: _TEX_SUPER.get(m.group(1), m.group(1)), body)
    body = re.sub(r"_\{([^}]*)\}", r"_\1", body)
    body = _TEX_CMD.sub("", body)
    body = _TEX_BRACES.sub("", body)
    return body


def _once(token):
    """arXiv HTML gives each formula twice, as MathML then LaTeX ("p<0.01p<0.01"). Keep one copy."""
    plain = lambda s: re.sub(r"[\^_{}]", "", s).replace("−", "-")
    head, core, tail = re.fullmatch(r"([(\[]*)(.*?)([)\],.;:]*)", token, re.S).groups()
    for cut in range(2, len(core) - 1):
        first, second = core[:cut], core[cut:]
        # Plain digits are left alone: "2020" may be a real number.
        if plain(first) == plain(second) and not (first + second).isalnum():
            return head + second.replace("R^2", "R²") + tail
    return token


def clean_quote(text):
    """Display-time cleanup of formulas that arXiv HTML repeats. The stored quote stays exact."""
    for tex, sign in (("times", "×"), ("pm", "±"), ("rightarrow", "→"), ("to", "→"), ("sim", "∼")):
        # Closing the gap before a number keeps the second copy in one piece, so it can match the first.
        text = re.sub(rf"\\{tex}(?![a-zA-Z])(?:\s+(?=[\d.−-]))?", sign, text)
    text = re.sub(r"→\\to", "→", text)          # "Day→\toNight" has no gap after the command
    out = re.sub(r"\S+", lambda m: _once(m[0]), detex(text))
    out = re.sub(r"(\d+\.\d+[%×]?)\1(?![\d.])", r"\1", out)          # one end of a range: "17.217.2–18.718.7"
    out = re.sub(r"([×→∼±])\1", r"\1", out)
    return re.sub(r"\^([-−]?\d+)", lambda m: "".join(_TEX_SUPER[c] for c in m[1].replace("−", "-")), out)


_REPEAT_UNIT = re.compile(r"(?:%|×|k|K|M|ms|dB|pp|m/s|_1)?$")
_LAST_NUMBER = re.compile(r"([−\-]?\d+(?:[.,]\d+)?(?:%|×|k|K|M|ms|dB|pp|m/s)?)$")


def _norm_repeat(text):
    return (text.replace("−", "-").replace("\u200b", "").replace("\u2009", "")
            .replace("\\!", "").replace(" ", "").replace("_", ""))


def _skip_repeat(shown, rest):
    """How many leftover characters are a second copy of the text just shown."""
    if not rest or not shown:
        return 0
    # Exact suffix repeats, including a unit on the first copy only.
    for k in range(len(shown), 0, -1):
        suffix = shown[-k:]
        nxt = lambda text, n: text[n:n + 1]
        if rest.startswith(suffix) and not (suffix[-1:].isdigit() and nxt(rest, len(suffix)).isdigit()):
            return k
        bare = _REPEAT_UNIT.sub("", suffix)
        if bare and rest.startswith(bare) and not (bare[-1:].isdigit() and (nxt(rest, len(bare)).isdigit() or nxt(rest, len(bare)) == ".")):
            return len(bare)
        # Same phrase after dropping thin spaces and LaTeX marks.
        want, got = _norm_repeat(suffix), _norm_repeat(rest)
        if want and got.startswith(want) and not (want[-1:].isdigit() and (nxt(got, len(want)).isdigit() or nxt(got, len(want)) == ".")):
            skip, seen = 0, ""
            while skip < len(rest) and _norm_repeat(seen) != want:
                seen += rest[skip]
                skip += 1
            if _norm_repeat(seen) == want:
                return skip
        if bare:
            want, got = _norm_repeat(bare), _norm_repeat(rest)
            if want and got.startswith(want) and not (want[-1:].isdigit() and (nxt(got, len(want)).isdigit() or nxt(got, len(want)) == ".")):
                skip, seen = 0, ""
                while skip < len(rest) and _norm_repeat(seen) != want:
                    seen += rest[skip]
                    skip += 1
                if _norm_repeat(seen) == want:
                    return skip
    last = _LAST_NUMBER.search(shown)
    if last:
        token, bare = last.group(1), _REPEAT_UNIT.sub("", last.group(1))
        for cand in (token, bare, token.replace("−", "-"), bare.replace("−", "-")):
            if cand and rest.startswith(cand):
                return len(cand)
        # "−30×3\\!-\\!30×": the leftover still names the same number.
        target = _norm_repeat(bare)
        cleaned = _norm_repeat(rest)
        if target and (cleaned.startswith(target) or cleaned.startswith(target.lstrip("-")) or
                       (target.lstrip("-") and target.lstrip("-") in cleaned[:len(target) + 4])):
            skip, seen = 0, ""
            while skip < len(rest) and target.lstrip("-") not in _norm_repeat(seen):
                seen += rest[skip]
                skip += 1
            if target.lstrip("-") in _norm_repeat(seen):
                # Keep going through a glued unit on the leftover copy.
                while skip < len(rest) and rest[skip] in "%×kKm":
                    skip += 1
                return skip
    return 0


def only_drops_repeats(shown, quote):
    """Some repeats a rule can't judge, such as "4343 seconds" for 43, so evidence can carry its own `shown` text.
    True when the only thing missing from the cleaned quote is a second copy of what comes right before it."""
    full, places = clean_quote(quote), {0}          # places in the quote that the text so far can have reached
    for i in range(len(shown) + 1):
        for at in sorted(places):
            skip = _skip_repeat(shown[:i], full[at:])
            if skip:
                places.add(at + skip)
            for k in range(1, i + 1):
                for gap in ("", " "):
                    if full.startswith(gap + shown[i - k:i], at):
                        places.add(at + len(gap) + k)
        if i < len(shown):
            places = {at + 1 for at in places if full[at:at + 1] == shown[i]}
    return len(full) in places
