"""The site's colours. Their values live once, at the top of assets/styles.css."""
import re
from pathlib import Path

STYLES = Path(__file__).resolve().parent / "assets" / "styles.css"
PALETTE = dict(re.findall(r"--([\w-]+): (#[0-9a-f]{6});", STYLES.read_text(encoding="utf-8")))

# The only colours allowed outside the named set. share.png is a picture and is exempt as a whole.
EXCEPTIONS = {"youtube": "#e23b3b", "x": "#16324f", "mark-white": "#fff", "heart": "#e0246a"}
EXEMPT_PICTURES = ("share.png", "icon.svg")

# Which named colour each chart group uses. Only one grouping shows at a time.
GROUPS = {
    "use": {"Robots and planning": "use-robots", "Medicine and biology": "use-medicine", "Vision and video": "use-vision",
            "Theory and training": "use-theory", "Science and engineering": "use-science", "Language": "use-language",
            "Audio": "use-audio", "Others": "use-others"},
    "modality": {"Image": "use-language", "Video": "use-vision", "Time series": "use-robots",
                 "Structured": "use-theory", "Text": "use-science", "Audio": "use-audio", "3D": "use-medicine",
                 "Action": "use-theory", "Other": "use-others", "Theory / no data": "use-others"},
    "published": {"Conference": "use-robots", "Workshop": "use-vision", "Journal": "use-science", "No venue found": "use-others"},
}


def colours(group):
    return {name: PALETTE[key] for name, key in GROUPS[group].items()}


def contrast(a, b):
    def light(value):
        parts = [int(value[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b_ = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
        return 0.2126 * r + 0.7152 * g + 0.0722 * b_
    high, low = sorted((light(a), light(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)
