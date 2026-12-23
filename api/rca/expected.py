"""What net sales should have been: a trend line through the earlier windows, and a normal range
around it (plan section 4.2)."""
import itertools
import math
import statistics
from dataclasses import dataclass

import pandas as pd

from ..filters import build_where
from ..metrics import with_

SPREADS = 2          # the normal range is this many spreads each side ...
SALES_FLOOR = 0.05   # ... and never narrower than this share of expected sales
PIECE = ["platform", "city", "product"]
SUMS = ["gmv", "net_sales", "units"]


@dataclass(frozen=True)
class PlatformExpected:
    expected: float
    average: float       # plain average of the earlier windows
    actual: float

    @property
    def factor(self):
        """Lifts a small piece's average onto the platform's trend, so pieces add up to the total."""
        return self.expected / self.average if self.average else 0.0


@dataclass(frozen=True)
class Expected:
    expected: float
    actual: float
    low: float
    high: float
    platforms: dict
    backs: tuple         # steps back of the windows used

    @property
    def outside(self):
        return not self.low <= self.actual <= self.high


def _line(points):
    """Slope and level (at x = 0) of the median line, which one odd window does not bend."""
    slope = statistics.median((y2 - y1) / (x2 - x1) for (x1, y1), (x2, y2) in itertools.combinations(points, 2))
    return slope, statistics.median(y - slope * x for x, y in points)


def _spread(misses):
    return math.sqrt(sum(m * m for m in misses) / (len(misses) - 2))


def trend(points):
    """(value at x = 0, spread around the line) for points (x, y) with x below 0."""
    slope, level = _line(points)
    return max(level, 0.0), _spread([y - level - slope * x for x, y in points])


def band(value, spread, floor):
    half = max(SPREADS * spread, floor * value)
    return max(value - half, 0.0), value + half


def sales_sql(f):
    where, params = build_where(f, by_date=True)
    sums = ", ".join(f"TOTAL({c}) AS {c}" for c in SUMS)
    return (f"SELECT {', '.join(PIECE)}, {sums} FROM fact_sales WHERE {where} GROUP BY {', '.join(PIECE)}", params)


def read_sales(conn, scope, wins):
    """Sums per window, platform, city and variant. Window 0 is the scope itself."""
    parts = []
    for back, a, b in [(0, scope.date_from, scope.date_to), *wins]:
        rows = conn.execute(*sales_sql(with_(scope, date_from=a, date_to=b))).fetchall()
        parts.append(pd.DataFrame(rows, columns=PIECE + SUMS).assign(back=back))
    return pd.concat(parts, ignore_index=True)


def expected_sales(rows, wins):
    """rows: read_sales. Each platform has its own line. The scope is their sum."""
    backs = [w.back for w in wins]
    net = rows.groupby(["platform", "back"])["net_sales"].sum()
    platforms, misses = {}, [0.0] * len(backs)
    for p in sorted(rows["platform"].unique()):
        past = [float(net.get((p, b), 0.0)) for b in backs]
        slope, level = _line([(-b, y) for b, y in zip(backs, past)])
        misses = [m + y - (level - slope * b) for m, y, b in zip(misses, past, backs)]
        platforms[p] = PlatformExpected(max(level, 0.0), sum(past) / len(past), float(net.get((p, 0), 0.0)))
    total = sum(p.expected for p in platforms.values())
    low, high = band(total, _spread(misses), SALES_FLOOR)
    return Expected(total, sum(p.actual for p in platforms.values()), low, high, platforms, tuple(backs))


def pieces(rows, exp):
    """One row per platform, city and variant: expected (g0, n0, u0) and actual (g1, n1, u1)
    GMV, net sales and units. A window with no sale of a variant counts as 0."""
    past = rows[rows["back"] > 0].groupby(PIECE)[SUMS].sum() / len(exp.backs)
    past = past.mul(past.index.get_level_values("platform").map(lambda p: exp.platforms[p].factor).to_numpy(float), axis=0)
    now = rows[rows["back"] == 0].groupby(PIECE)[SUMS].sum()
    out = past.set_axis(["g0", "n0", "u0"], axis=1).join(now.set_axis(["g1", "n1", "u1"], axis=1), how="outer")
    return out.fillna(0.0).reset_index()
