"""What a case looks at, and the earlier windows it is compared with (plan section 4.1 and 4.2)."""
import datetime as dt
from typing import NamedTuple

from ..envelope import ApiError
from ..filters import parse_filter

MAX_DAYS = 14
WINDOWS = 4          # compare with this many earlier windows
MIN_WINDOWS = 3      # fewer than this is too little to draw a trend line
MAX_BACK = 8         # never look further back than this many windows


class Window(NamedTuple):
    back: int        # how many steps before the scope, so the trend line keeps gaps
    date_from: str
    date_to: str


def _date(iso):
    return dt.date.fromisoformat(iso)


def _days(date_from, date_to):
    a, b = _date(date_from), _date(date_to)
    return [(a + dt.timedelta(days=i)).isoformat() for i in range((b - a).days + 1)]


def _step(scope):
    """Whole weeks between windows, so weekdays match and windows never overlap."""
    length = len(_days(scope.date_from, scope.date_to))
    return 7 * -(-length // 7)


def parse_scope(body, known):
    f = parse_filter(body, known)
    if f.nothing_picked:
        raise ApiError(422, "BAD_SCOPE", "Pick at least one value in every filter, or clear the filter to use all.")
    if len(_days(f.date_from, f.date_to)) > MAX_DAYS:
        raise ApiError(422, "BAD_SCOPE", f"Pick {MAX_DAYS} days or fewer to investigate.")
    return f


def days_with_data(conn, scope):
    """The days that hold sales for every platform in the scope.

    A platform that never sold before the scope is new, so it does not block the older days.
    City and product filters play no part: a city with no sales is a finding, not missing data."""
    first = (_date(scope.date_from) - dt.timedelta(days=_step(scope) * MAX_BACK)).isoformat()
    by_platform = {}
    for platform, day in conn.execute("SELECT DISTINCT platform, date FROM rollup_sales_day WHERE date BETWEEN ? AND ?",
                                      (first, scope.date_to)):
        if scope.platforms is None or platform in scope.platforms:
            by_platform.setdefault(platform, set()).add(day)
    if not by_platform:
        return set()
    old = [d for d in by_platform.values() if min(d) < scope.date_from]
    return set.intersection(*old) if old else set().union(*by_platform.values())


def windows(scope, days, events=()):
    """The earlier windows to compare with, oldest first. days: days_with_data.
    events: (from, to, name) of marked events such as Diwali."""
    missing = [d for d in _days(scope.date_from, scope.date_to) if d not in days]
    if missing:
        raise ApiError(422, "NO_DATA", "Sales data is missing for " + ", ".join(missing)
                       + ". Load it first, or pick other dates.")
    step, found = _step(scope), []
    for back in range(1, MAX_BACK + 1):
        shift = dt.timedelta(days=step * back)
        a, b = (_date(scope.date_from) - shift).isoformat(), (_date(scope.date_to) - shift).isoformat()
        if any(ev[0] <= b and ev[1] >= a for ev in events) or not days.issuperset(_days(a, b)):
            continue
        found.append(Window(back, a, b))
        if len(found) == WINDOWS:
            break
    if len(found) < MIN_WINDOWS:
        raise ApiError(422, "NOT_ENOUGH_HISTORY",
                       f"Not enough past data. This needs at least {MIN_WINDOWS} earlier periods with full data "
                       f"and found {len(found)}, so {MIN_WINDOWS - len(found)} more needed.")
    return found[::-1]
