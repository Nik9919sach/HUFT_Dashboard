"""The one filter every widget sends: check it, then turn it into bound SQL conditions."""
import datetime
from dataclasses import dataclass

from .envelope import ApiError

LISTS = ("platforms", "cities", "brands", "categories", "products")
CAPS = {"platforms": 10, "cities": 400, "brands": 500, "categories": 200, "products": 2000}


@dataclass(frozen=True)
class Filter:
    date_from: str
    date_to: str
    platforms: tuple | None = None
    cities: tuple | None = None
    brands: tuple | None = None
    categories: tuple | None = None
    products: tuple | None = None

    @property
    def nothing_picked(self):
        """An empty list (not null) means the user cleared a filter: return an empty result."""
        return any(getattr(self, k) == () for k in LISTS)


def _bad(msg):
    return ApiError(422, "BAD_FILTER", msg)


def _date(v, name):
    if not isinstance(v, str) or len(v) != 10:
        raise _bad(f"'{name}' must be a date like 2026-10-01")
    try:
        datetime.date.fromisoformat(v)
    except ValueError:
        raise _bad(f"'{name}' is not a real date: {v}")
    return v


def parse_filter(body, known):
    if not isinstance(body, dict):
        raise _bad("Filter must be a JSON object")
    d_from, d_to = _date(body.get("from"), "from"), _date(body.get("to"), "to")
    if d_from > d_to:
        raise _bad("'from' is after 'to'")
    out = {}
    for key in LISTS:
        v = body.get(key)
        if v is None:
            out[key] = None
            continue
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise _bad(f"'{key}' must be a list of names or null")
        if len(v) > CAPS[key]:
            raise _bad(f"Too many values in '{key}' (max {CAPS[key]})")
        for x in v:
            if x not in known.get(key, ()):
                raise _bad(f"Unknown {key[:-1] if key != 'categories' else 'category'}: {x}")
        out[key] = tuple(sorted(set(v)))
    return Filter(d_from, d_to, **out)


def build_where(f, by_date=False):
    """SQL for fact_sales-shaped tables. Values are always bound, never pasted into the text.

    by_date: read the few days asked for, and never go through a whole platform with ix_sales_ppd
    (one Blinkit week took 46 s that way on 90 days). The + keeps a column out of index choice."""
    plus = "+" if by_date else ""
    parts, params = ["date BETWEEN ? AND ?"], [f.date_from, f.date_to]

    def in_list(col, vals):
        if vals is None:
            return
        if not vals:
            parts.append("0=1")
            return
        parts.append(f"{col} IN ({','.join('?' * len(vals))})")
        params.extend(vals)

    in_list(plus + "platform", f.platforms)
    in_list(plus + "city", f.cities)
    in_list(plus + "product", f.products)
    for col, vals in (("brand", f.brands), ("category", f.categories)):
        if vals is None:
            continue
        if not vals:
            parts.append("0=1")
            continue
        parts.append(f"({plus}platform, {plus}product) IN (SELECT platform, variant FROM dim_product "
                     f"WHERE {col} IN ({','.join('?' * len(vals))}))")
        params.extend(vals)
    return " AND ".join(parts), params
