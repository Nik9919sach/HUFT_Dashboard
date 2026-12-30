"""One RCA case as an Excel file (plan step 7). Written from the saved run, never from the live data,
so the file always equals the page. Totals are plain values, so they also show in a phone preview."""
from datetime import datetime, timedelta, timezone
from io import BytesIO

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .. import fmt as text_fmt
from . import tree
from .store import STATUS

IST = timezone(timedelta(hours=5, minutes=30))
BOLD, TITLE, NOTE = Font(bold=True), Font(bold=True, size=14), Font(color="595959")
HEAD = PatternFill("solid", fgColor="EDEBE6")
PCT, DAY, TIME, COUNT, ONE = "0.0%", "d mmm yyyy", "d mmm yyyy, h:mm AM/PM", "#,##0", "#,##0.0"
DEPTH = {"net": 0, "orders": 1, "aov": 1, "atq": 2, "asp": 2, "mrp": 3, "discount": 3, "mix": 3}
# What to print before the numbers on each level: (header, field).
PLACE = [("Region", "region")]
PRODUCT = [("Size", "size"), ("Platform", "platform"), ("Brand", "brand"), ("Category", "category")]
LEVELS = [("day", "Day", []), ("platform", "Platform", []), ("region", "Region", []), ("city", "City", PLACE),
          ("brand", "Brand", []), ("category", "Category", []), ("variant", "Variant", PRODUCT)]


def _inr(v):
    """Lakh and crore commas. Excel allows two conditions in a format, so the sign picks the format.
    It adds the minus itself only in the last part."""
    if v is not None and v < 0:
        return r"[<=-9999999.5]-##\,##\,##\,##0;[<=-99999.5]-##\,##\,##0;##,##0"
    return r"[>=9999999.5]##\,##\,##\,##0;[>=99999.5]##\,##\,##0;##,##0"


def _date(iso):
    return datetime.strptime(iso, "%Y-%m-%d")


def _time(seconds):
    return datetime.fromtimestamp(seconds, IST).replace(tzinfo=None)


def _share(points):
    return None if points is None else points / 100


def _put(ws, row, col, value, fmt=None, font=None):
    if isinstance(value, str):
        value = ILLEGAL_CHARACTERS_RE.sub("", value)
    cell = ws.cell(row, col, value)
    if isinstance(value, str):
        cell.data_type = "s"            # a name that starts with = is text, never a formula
    if fmt:
        cell.number_format = _inr(value) if fmt == "inr" else fmt
    if font:
        cell.font = font
    return cell


def _widths(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _table(ws, cols, rows, at=1, total=None):
    """cols: (header, format, value of a row). Returns the row after the table."""
    for c, (header, fmt, _get) in enumerate(cols, 1):
        cell = _put(ws, at, c, header, font=BOLD)
        cell.fill = HEAD
        cell.alignment = Alignment(horizontal="right" if fmt else "left", vertical="top", wrap_text=True)
    for r, row in enumerate(rows, at + 1):
        for c, (_header, fmt, get) in enumerate(cols, 1):
            _put(ws, r, c, get(row), fmt)
    end = at + len(rows) + 1
    if total:
        _put(ws, end, 1, "Total", font=BOLD)
        for c, (header, fmt, get) in enumerate(cols, 1):
            if header in total:
                _put(ws, end, c, sum(get(row) or 0 for row in rows), fmt, BOLD)
        end += 1
    return end


def _field(key):
    return lambda r: r.get(key)


def _percent(key):
    return lambda r: _share(r.get(key))


SALES = [("Expected", "inr", _field("expected")), ("Actual", "inr", _field("actual")), ("Gap", "inr", _field("gap")),
         ("Own change", PCT, lambda r: r["gap"] / r["expected"] if (r["expected"] or 0) > 0 else None)]
SUMMED = ("Expected", "Actual", "Gap", "Units expected", "Units actual")


def _alert(case):
    """What the weekly check found, one line for each box outside its range."""
    lines = []
    for a in case["alert"]:
        f = text_fmt.pct if a["unit"] == "%" else text_fmt.whole if a["box"] == "orders" else text_fmt.money
        label = tree.BOXES[a["box"]][1] if a["box"] in ("asp", "mrp") else tree.BOXES[a["box"]][1].lower()
        lines.append(f"{a['scope']} {label} {f(a['actual'])}, normal range {f(a['low'])} to {f(a['high'])}")
    if case["muted"]:
        lines.append("This week has a marked event, so a change is expected.")
    return "\n".join(lines)


def _follow(ws, f):
    """What people added, as it is now. Everything else in the file is from the saved run."""
    _put(ws, 1, 1, "Actions", font=TITLE)
    back = lambda a: a["recheck"] or {}  # noqa: E731
    at = _table(ws, [("Action", None, _field("action")), ("Owner", None, _field("owner")), ("Due", DAY, lambda a: _date(a["due"])),
                     ("Done", None, lambda a: "Yes" if a["done"] else "No"),
                     ("Recheck", None, lambda a: back(a).get("result", "Not checked yet").capitalize()),
                     ("Change in the recheck week", PCT, lambda a: _share(back(a).get("change_pct")))], f["actions"], 3) + 1
    _put(ws, at, 1, "Notes and history", font=TITLE)
    _table(ws, [("Text", None, _field("text")), ("Kind", None, lambda n: {"cause": "Real cause", "note": "Note", "log": "History"}[n["kind"]]),
                ("At", TIME, lambda n: _time(n["at"])), ("By", None, _field("who")),
                ("Likely reason was", None, lambda n: "No likely reason" if n["verdict"] == "none" else (n["verdict"] or "").capitalize() or None)], f["notes"], at + 2)
    _widths(ws, [60, 20, 22, 14, 20, 16])


def _summary(ws, case):
    r, e = case["result"], case["result"]["expected"]
    _put(ws, 1, 1, "RCA case " + str(case["id"]), font=TITLE)
    lines = [("Result", r["headline"], None), ("Filters", case["title"], None),
             ("From", _date(case["from"]), DAY), ("To", _date(case["to"]), DAY), None,
             ("Expected net sales", e["expected"], "inr"), ("Actual net sales", e["actual"], "inr"),
             ("Gap", e["gap"], "inr"), ("Change", _share(e["change_pct"]), PCT),
             ("Normal range, low", e["low"], "inr"), ("Normal range, high", e["high"], "inr"),
             ("Outside the normal range", "Yes" if e["outside"] else "No", None), None,
             ("Started by", case["started_by"], None), ("Run", case["run_no"], "0"),
             ("Run at", _time(case["ran_at"]), TIME)]
    if case.get("follow"):
        f = case["follow"]
        lines += [("Status", STATUS[f["status"]], None), ("Real cause", f["cause"]["text"] if f["cause"] else "Not saved yet", None)]
    if case.get("alert"):
        lines.append(("What started it", _alert(case), None))
    if r.get("test_data"):
        lines.append(("Data", r["test_data"], None))
    for i, line in enumerate(lines, 3):
        if line:
            _put(ws, i, 1, line[0], font=BOLD).alignment = Alignment(vertical="top")
            _put(ws, i, 2, line[1], line[2]).alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    _put(ws, len(lines) + 4, 1, "Money is in INR.", font=NOTE)
    _widths(ws, [28, 70])


def _act_on(ws, r):
    short = r["short_list"]
    new_rule = any("stands_out" in x for x in short["rows"])       # cases run from 30 Dec 2026
    _put(ws, 1, 1, ("The biggest city and variant pairs across all places and products. Stands out marks the pairs in the places and products that stand out."
                    if new_rule else "The biggest city and variant pairs in the places and products that stand out.") if short["why"] == "found"
         else "Nothing stands out, so these are only the biggest gaps. They are not the reason.", font=NOTE)
    cols = [("City", None, _field("city")), ("Region", None, _field("region")), ("Variant", None, _field("label"))] + [
        (h, None, _field(k)) for h, k in PRODUCT] + SALES
    if new_rule:
        cols += [("Stands out", None, lambda x: "Yes" if x.get("stands_out") else None)]
    why = {(i["platform"], i["city"], i["product"]): i for i in r.get("why") or []}
    if why:
        def of(row):
            return why.get((row["platform"], row["city"], row["product"]))
        cols += [("Likely reason", None, lambda x: _likely(of(x)) if of(x) else None),
                 ("Do now", None, lambda x: of(x)["action"]["now"] if of(x) else None)]
    if short["rows"]:
        end = _table(ws, cols, short["rows"], 3, SUMMED)
        _put(ws, end, 1, "Whole gap", font=BOLD)
        _put(ws, end, [c[0] for c in cols].index("Gap") + 1, r["expected"]["gap"], "inr", BOLD)
    else:
        _put(ws, 3, 1, "No rows.")
    _widths(ws, [20, 12, 44, 14, 12, 20, 24, 14, 14, 14, 12, 44, 70])


ITEM = [("City", None, _field("city")), ("Variant", None, _field("label"))]


def _likely(item):
    return item["likely"]["label"] if item["likely"] else "Needs your input"


def _wrap(ws, at, end, *cols):
    for row in ws.iter_rows(min_row=at, max_row=end):
        for cell in row:
            cell.alignment = Alignment(horizontal=cell.alignment.horizontal, vertical="top",
                                       wrap_text=cell.column in cols or cell.alignment.wrap_text)


def _why(ws, r):
    items = r["why"]
    _put(ws, 1, 1, "The likely reason, from the numbers we have. It is not proof. The team confirms it.", font=NOTE)
    if not items:
        _put(ws, 3, 1, "Nothing fell enough to need a reason.")
        return
    end = _table(ws, ITEM + [("Size", None, _field("size")), ("Platform", None, _field("platform")), ("Gap", "inr", _field("gap")),
                             ("Likely reason", None, _likely), ("Do now", None, lambda i: i["action"]["now"]),
                             ("Stop it next time", None, lambda i: i["action"]["next"])], items, 3)
    _put(ws, end + 1, 1, "Every cause that was checked", font=BOLD)
    causes = [c | {"city": i["city"], "variant": i["label"]} for i in items for c in i["causes"]]
    end = _table(ws, [("City", None, _field("city")), ("Variant", None, _field("variant")), ("Side", None, _field("side")),
                      ("Result", None, lambda c: c["state"].capitalize()), ("", None, lambda c: None),
                      ("Cause", None, _field("label")), ("Evidence", None, _field("text"))], causes, end + 2)
    steps = [s | {"city": i["city"], "variant": i["label"]} for i in items for s in i["ladder"]]
    if steps:
        _put(ws, end + 1, 1, "Why, and why again", font=BOLD)
        end = _table(ws, [("City", None, _field("city")), ("Variant", None, _field("variant")), ("", None, lambda s: None),
                          ("", None, lambda s: None), ("", None, lambda s: None), ("Question", None, _field("question")),
                          ("Answer", None, _field("answer"))], steps, end + 2)
    _widths(ws, [20, 44, 14, 14, 14, 44, 70, 44])
    _wrap(ws, 3, end, 6, 7, 8)


def _warehouse(ws, r):
    _put(ws, 1, 1, "Units received in 14 days at the warehouses tagged to the city, against the 4 weeks before. When a city has "
                   "more than one warehouse, we cannot say which one served it.", font=NOTE)
    rows = [{"city": i["city"], "variant": i["label"], "platform": i["platform"], "note": i["warehouse_note"],
             "until": i["supply_until"]} | w for i in r["why"] for w in i["warehouses"] or [{}]]
    if not rows:
        _put(ws, 3, 1, "No rows.")
        return

    def of(part, whole):
        return lambda w: w[part] / w[whole] if w.get(whole) else None
    end = _table(ws, [("City", None, _field("city")), ("Variant", None, _field("variant")), ("Platform", None, _field("platform")),
                      ("Warehouse", None, _field("warehouse")), ("Received", COUNT, _field("received")), ("Usual", COUNT, _field("usual")),
                      ("Received, % of usual", PCT, of("received", "usual")), ("Ordered", COUNT, _field("ordered")),
                      ("Received, % of ordered", PCT, of("received", "ordered")),
                      ("14 days up to", DAY, lambda w: _date(w["until"]) if w["until"] else None),
                      ("Latest short POs", None, lambda w: ", ".join(w.get("pos") or []) or None), ("Note", None, _field("note"))], rows, 3)
    _widths(ws, [20, 44, 12, 34, 12, 12, 14, 12, 14, 14, 44, 60])
    _wrap(ws, 3, end, 11, 12)


def _moved(ws, r):
    _put(ws, 1, 1, "Units per city and ASP can pull net sales in opposite ways, so read them together. "
                   "The effect of discount is shown only as a %.", font=NOTE)

    def fmt(b):
        return PCT if b["unit"] == "%" else {"orders": COUNT, "atq": ONE}.get(b["key"], "inr")

    def value(b, key):
        return _share(b[key]) if b["unit"] == "%" else b[key]
    # Names come from the tree, not the saved case, so a case saved before 30 Dec 2026 gets the new ones.
    cols = [("Driver", None, lambda b: "    " * DEPTH[b["key"]] + tree.BOXES[b["key"]][1]),
            ("Unit", None, lambda b: "INR" if b["key"] == "net" else "% of MRP" if b["key"] == "discount" else tree.BOXES[b["key"]][2]),
            ("Expected", COUNT, lambda b: value(b, "expected")), ("Actual", COUNT, lambda b: value(b, "actual")),
            ("Effect on net sales (INR)", "inr", _field("effect")),
            ("Effect, % of expected sales", PCT, _percent("effect_pct")),
            ("Note", None, lambda b: "Outside normal range" if b["outside"] else None)]
    _table(ws, cols, r["tree"], 3)
    for i, b in enumerate(r["tree"], 4):            # each part has its own unit
        for c in (3, 4):
            f, cell = fmt(b), ws.cell(i, c)
            cell.number_format = _inr(cell.value) if f == "inr" else f
    _widths(ws, [32, 18, 16, 16, 18, 18, 22])


def _movers(ws, r):
    _put(ws, 1, 1, "Cities and variants outside their own normal range. They can hide behind a total that looks fine.", font=NOTE)
    at = 3
    for by, title, extra in (("city", "City", PLACE), ("variant", "Variant", PRODUCT)):
        rows = r["movers"][by]
        if rows:
            at = _table(ws, [(title, None, _field("label"))] + SALES + [(h, None, _field(k)) for h, k in extra], rows, at) + 1
        else:
            _put(ws, at, 1, "No " + ("cities." if by == "city" else "variants."))
            at += 2
    _widths(ws, [44, 14, 14, 14, 12, 14, 14, 20, 24])


def _level(ws, by, title, extra, rows, e):
    def note(row):                                  # the same marks as on the page
        if row.get("follow") and e["outside"] and row["gap"] * e["gap"] > 0:
            return "Stands out"
        return "Outside its range" if row.get("outside") else None
    first = (title, DAY, lambda x: _date(x["day"])) if by == "day" else (title, None, _field("label"))
    cols = [first] + [(h, None, _field(k)) for h, k in extra] + SALES
    if by != "day":
        cols.append(("Share of the gap", PCT, _percent("share_pct")))
    if any(x.get("units_expected") is not None for x in rows):
        cols += [("Units expected", COUNT, _field("units_expected")), ("Units actual", COUNT, _field("units_actual"))]
    cols.append(("Note", None, note))
    _table(ws, cols, rows, total=SUMMED)
    ws.freeze_panes = "B2"
    if rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(rows) + 1}"       # the total stays out of it
    _widths(ws, [44 if by == "variant" else 24] + [{"Size": 14, "Platform": 12}.get(h, 22) for h, _k in extra]
            + [14] * (len(cols) - 2 - len(extra)) + [20])
    for i, c in enumerate(cols, 1):
        if c[0] in ("Share of the gap", "Units expected"):          # room for the filter arrow
            ws.column_dimensions[get_column_letter(i)].width = 20


def _how(ws, case):
    r, limit = case["result"], case["result"]["limits"]
    lines = ["Expected sales follow the trend of the earlier periods below.",
             f"The normal range is {limit['spreads']} times the usual swing, and at least {100 * limit['sales_floor']:g}% each side.",
             f"A place or product stands out when it has at least {limit['min_share']:g}% of the gap, {limit['min_weight']:g} times "
             f"its fair share, an own change of {limit['min_change']:g}% or more, and at least {limit['min_units']:g} units.",
             "Share of the gap is out of everything that moved the same way, so rises and falls each add up to 100%.",
             "The reasons are likely ones. They come from comparing the numbers and do not prove why.",
             "The numbers are the ones saved when the case ran. Later data does not change them."]
    if r.get("events"):
        day = lambda iso: f"{_date(iso):%d %b %Y}".lstrip("0")  # noqa: E731
        lines.insert(1, "Marked events near these dates: " + ", ".join(f"{e['name']} ({day(e['from'])} to {day(e['to'])})" for e in r["events"])
                     + ". Earlier periods with one were not compared with.")
    for i, text in enumerate(lines, 1):
        _put(ws, i, 1, text)
    at = len(lines) + 2
    for c, head in enumerate(("", "From", "To"), 1):
        _put(ws, at, c, head or None, font=BOLD)
    for i, w in enumerate(r["windows"], 1):
        _put(ws, at + i, 1, f"Earlier period {i}")
        _put(ws, at + i, 2, _date(w["from"]), DAY)
        _put(ws, at + i, 3, _date(w["to"]), DAY)
    _put(ws, at + len(r["windows"]) + 2, 1, "Data version")
    _put(ws, at + len(r["windows"]) + 2, 2, case["data_version"], "0")
    _widths(ws, [24, 14, 14])


def filename(case):
    return f"HUFT RCA case {case['id']}, {case['from']} to {case['to']}.xlsx"


def workbook_bytes(case):
    """case: as store.get_case returns it, with a result."""
    wb, r = Workbook(), case["result"]
    wb.active.title = "Summary"
    _summary(wb.active, case)
    if case.get("follow"):
        _follow(wb.create_sheet("Follow up"), case["follow"])
    _act_on(wb.create_sheet("Act on"), r)
    if "why" in r:                  # a case saved before 26 Dec 2026 has no reasons
        _why(wb.create_sheet("Why"), r)
        _warehouse(wb.create_sheet("Warehouse"), r)
    _moved(wb.create_sheet("What moved"), r)
    _movers(wb.create_sheet("Moved unusually"), r)
    rows = {lv["by"]: lv["rows"] for lv in r["levels"]} | {"day": r["days"]}
    for by, title, extra in LEVELS:
        _level(wb.create_sheet(title), by, title, extra, rows[by], r["expected"])
    _how(wb.create_sheet("How it was worked out"), case)
    for ws in wb:
        ws.page_setup.orientation, ws.page_setup.fitToHeight = "landscape", 0
        ws.sheet_properties.pageSetUpPr.fitToPage = True
    out = BytesIO()
    wb.save(out)
    return out.getvalue()
