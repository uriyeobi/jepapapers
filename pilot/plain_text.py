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
    return re.sub(r"\S+", lambda m: _once(m[0]), detex(text))
