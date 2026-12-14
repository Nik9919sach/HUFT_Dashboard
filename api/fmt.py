"""The page's number formats (app.js FMT: Intl.NumberFormat "en-IN"), for text built on the server."""
import math
from decimal import ROUND_HALF_UP, Decimal

DASH = "–"


def _group(int_text):
    """Indian grouping: the last three digits, then pairs (12,34,567)."""
    neg = int_text.startswith("-")
    d = int_text.lstrip("-")
    if len(d) > 3:
        head, tail = d[:-3], d[-3:]
        pairs = []
        while len(head) > 2:
            pairs.insert(0, head[-2:])
            head = head[:-2]
        d = ",".join([head] + pairs + [tail])
    return ("-" if neg else "") + d


def _js_round(v):
    return math.floor(v + 0.5)        # Math.round: halves go up


def money(v):
    return DASH if v is None else "₹" + _group(str(_js_round(v)))


def whole(v):
    return DASH if v is None else _group(str(_js_round(v)))


def one(v):
    if v is None:
        return DASH
    q = Decimal(v).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)   # exact value of the double, as Intl does
    whole_part, frac = f"{q:.1f}".split(".")
    return _group(whole_part) + "." + frac


def pct(v):
    return DASH if v is None else one(v) + "%"
