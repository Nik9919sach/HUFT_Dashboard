"""The RCA page's calls. Everyone needs the rca page switched on.

  POST /api/v1/rca/cases             start a case with the dashboard's filters, run it and save it
  GET  /api/v1/rca/cases             the newest cases, without their numbers in full
  GET  /api/v1/rca/cases/<id>        one case with its latest run
  POST /api/v1/rca/cases/<id>/rerun  run it again on the data of today
  POST /api/v1/rca/cases/<id>/drill  {by, within}: one level inside a picked item
  GET  /api/v1/rca/cases/<id>/excel  the latest run as an Excel file
  POST /api/v1/rca/cases/<id>/status    {to, was}: open, review or closed. Closing needs a real cause
  POST /api/v1/rca/cases/<id>/notes     {kind: note|cause, text, verdict: useful|wrong|none}
  POST /api/v1/rca/cases/<id>/actions   {action, owner, due}
  POST /api/v1/rca/cases/<id>/actions/<aid>          {done: true|false}
  DELETE /api/v1/rca/cases/<id>/actions/<aid>        remove it, with a line in the history
  POST /api/v1/rca/cases/<id>/actions/<aid>/recheck  did the first full week after the due date come back?
  GET  /api/v1/rca/unread            the number on the sidebar badge
  GET  /api/v1/rca/alerts            automatic alerts: on or off, the last week checked, the marked events
  POST /api/v1/rca/alerts            admin: {on: true|false}
  POST /api/v1/rca/events            admin: mark an event {name, from, to}
  DELETE /api/v1/rca/events/<id>     admin: remove one
"""
import datetime as dt
import logging
import re

from flask import Response, current_app, g, request

from ..auth import store as users
from ..auth.guard import guard
from ..envelope import ApiError
from ..filters import LISTS
from ..metrics import all_platforms
from ..widgets import _body, _conn, known
from . import detect, drill, excel, run as run_mod, store
from .scope import parse_scope

log = logging.getLogger("huft.api")
EVENT_DAYS, EVENTS_MAX = 31, 200
WITHIN = ("platform", "region", "city", "brand", "category", "product")


def _cfg():
    return current_app.config["HUFT"]


def _cases():
    if "rca" not in g:
        g.rca = store.open_rca(_cfg().rca_db)
    return g.rca


def _version(conn):
    return int(conn.execute("SELECT value FROM meta WHERE key='data_version'").fetchone()[0])


def _names(conn):
    """{variant number: [platform, name, size]}. Numbers can change when the data is rebuilt, names do not."""
    return {v: [p, n or v, s] for v, p, n, s in conn.execute("SELECT variant, platform, variant_name, size FROM dim_product")}


def _saved_scope(scope, names):
    out = {"from": scope.date_from, "to": scope.date_to}
    for key in LISTS:
        v = getattr(scope, key)
        if v is not None:
            out[key] = [names[p] for p in v] if key == "products" else list(v)
    return out


def _title(saved, every):
    def words(values, many):
        return ", ".join(values) if len(values) <= 2 else f"{len(values)} {many}"
    picked = saved.get("platforms", every)       # the page always sends the names
    parts = ["All platforms" if set(every) <= set(picked) else words(picked, "platforms")]
    for key in ("cities", "brands", "categories"):
        if key in saved:
            parts.append(words(saved[key], key))
    if "products" in saved:
        parts.append(words([p[1] for p in saved["products"]], "variants"))
    return ", ".join(parts)


def _scope_from(saved, conn):
    """The saved filters on today's data, with each variant's number of today."""
    body = dict(saved)
    if "products" in saved:
        now = {tuple(n): v for v, n in _names(conn).items()}
        gone = [p[1] for p in saved["products"] if tuple(p) not in now]
        if gone:
            raise ApiError(422, "BAD_SCOPE", "Not in the product master any more: " + ", ".join(gone) + ".")
        body["products"] = [now[tuple(p)] for p in saved["products"]]
    return parse_scope(body, known(conn))


def _outcome(conn, make_scope, origin="manual"):
    """(data version, result, error). Whatever goes wrong, the case is kept with the reason."""
    version = _version(conn)
    try:
        return version, run_mod.run(conn, make_scope(), store.event_ranges(_cases()), detect.limits_for(origin)), None
    except ApiError as e:
        return version, None, e.message
    except Exception:
        log.exception("RCA run failed [%s]", g.request_id)
        return version, None, f"Something went wrong while running this case. Quote {g.request_id}."


def _get(cid):
    case = store.get_case(_cases(), cid)
    if case is None:
        raise ApiError(404, "NOT_FOUND", "No such case.")
    return case


def _shown(cid, conn):
    case = _get(cid)
    case["data_changed"] = case.pop("data_version") != _version(conn)
    return case


def _snapshot():
    """The data connection, held on one version while a daily run may be writing."""
    conn = _conn()
    conn.execute("BEGIN")
    return conn


def _audit(event, cid=None, detail=None):
    users.audit(g.auth, event, _cfg().clock(), g.user["username"], request.remote_addr, detail or f"case={cid}")


def _alerts():
    conn = _cases()
    problem = store.get_setting(conn, "check_problem")
    return {"on": store.alerts_on(conn), "last": store.last_check(conn), "problem_at": float(problem) if problem else None,
            "events": store.list_events(conn), "floor_pct": round(100 * detect.LIMITS.sales_floor),
            "price_pct": round(100 * detect.LIMITS.price_floor), "discount_pts": round(detect.LIMITS.discount_floor)}


def _event(body):
    """(from, to, name) or a clear refusal."""
    name = body.get("name")
    name = name.strip() if isinstance(name, str) else ""
    if not 1 <= len(name) <= 80:
        raise ApiError(422, "BAD_EVENT", "Give the event a name of up to 80 letters.")
    try:
        if not all(re.fullmatch(r"\d{4}-\d\d-\d\d", body[k]) for k in ("from", "to")):
            raise ValueError
        a, b = (dt.date.fromisoformat(body[k]) for k in ("from", "to"))
    except (KeyError, TypeError, ValueError):
        raise ApiError(422, "BAD_EVENT", "Pick the first and last day of the event.") from None
    if not 0 <= (b - a).days < EVENT_DAYS:
        raise ApiError(422, "BAD_EVENT", f"The last day must be on or after the first, and an event can be {EVENT_DAYS} days at most.")
    return a.isoformat(), b.isoformat(), name


def _text(body, key, most, what):
    v = body.get(key)
    v = v.strip() if isinstance(v, str) else ""
    if not 1 <= len(v) <= most:
        raise ApiError(422, "BAD_BODY", f"{what} needs 1 to {most} letters.")
    return v


def _day(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} {d:%b %Y}"


def _due(body, case):
    v = body.get("due")
    try:
        if not isinstance(v, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", v):
            raise ValueError
        dt.date.fromisoformat(v)
    except ValueError:
        raise ApiError(422, "BAD_BODY", "Pick a due date.") from None
    if v < case["to"]:
        raise ApiError(422, "BAD_BODY", f"The due date must be {_day(case['to'])} or later, the last day of this case.")
    return v


def _action(case, aid):
    action = next((a for a in case["follow"]["actions"] if a["id"] == aid), None)
    if action is None:
        raise ApiError(404, "NOT_FOUND", "This action is no longer on the case. Open the case again.")
    return action


def _recheck(conn, case, action):
    """The case's filters on the 7 days after the due date. The days from the problem to the due date
    are not compared with, or a fall that lasted would look normal."""
    if case["result"] is None:
        raise ApiError(422, "NO_RESULT", "This case could not run, so there is nothing to compare with. Press Run again first.")
    due = dt.date.fromisoformat(action["due"])
    a, b = ((due + dt.timedelta(days=n)).isoformat() for n in (1, 7))
    last = conn.execute("SELECT MAX(date) FROM rollup_sales_day").fetchone()[0]
    if last is None or last < b:
        raise ApiError(422, "TOO_EARLY", f"Recheck needs a full week of sales after the due date, up to {_day(b)}. "
                       + (f"The data ends on {_day(last)}." if last else "There is no data yet."))
    scope = _scope_from(case["scope"] | {"from": a, "to": b}, conn)
    events = store.event_ranges(_cases()) + [(case["from"], action["due"], "This case")]
    out = run_mod.recheck(conn, scope, events, detect.limits_for(case["origin"]), case["result"]["expected"])
    if case["alert"]:
        out["still"] = detect.still_out(conn, case["alert"], (a, b), events)
        if out["still"]:
            out["result"] = "still out"
    return out | {"at": _cfg().clock(), "who": g.user["username"]}


def register(app):
    @app.teardown_request
    def _close_rca(_exc):
        conn = g.pop("rca", None)
        if conn is not None:
            conn.close()

    @app.post("/api/v1/rca/cases")
    @guard("page:rca")
    def rca_start():
        conn = _snapshot()
        scope = parse_scope(_body(), known(conn))
        saved = _saved_scope(scope, _names(conn))
        cid = store.add_case(_cases(), saved, _title(saved, all_platforms(conn)), g.user["username"], _cfg().clock(), _outcome(conn, lambda: scope))
        _audit("rca_started", cid)
        return _shown(cid, conn)

    @app.get("/api/v1/rca/cases")
    @guard("page:rca")
    def rca_list():
        return {"cases": store.list_cases(_cases())}

    @app.get("/api/v1/rca/cases/<int:cid>")
    @guard("page:rca")
    def rca_case(cid):
        return _shown(cid, _conn())

    @app.get("/api/v1/rca/cases/<int:cid>/excel")
    @guard("page:rca")
    def rca_excel(cid):
        case = _get(cid)
        if case["result"] is None:
            raise ApiError(409, "NO_RESULT", "This case could not run, so there is no Excel for it.")
        return Response(excel.workbook_bytes(case), headers={
            "Content-Type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            "Content-Disposition": f'attachment; filename="{excel.filename(case)}"',
            "Cache-Control": "no-store"})

    @app.post("/api/v1/rca/cases/<int:cid>/rerun")
    @guard("page:rca")
    def rca_rerun(cid):
        case, conn = _get(cid), _snapshot()
        store.add_run(_cases(), cid, _cfg().clock(), _outcome(conn, lambda: _scope_from(case["scope"], conn), case["origin"]))
        _audit("rca_rerun", cid)
        return _shown(cid, conn)

    @app.post("/api/v1/rca/cases/<int:cid>/drill")
    @guard("page:rca")
    def rca_drill(cid):
        body, case, conn = _body(), _get(cid), _snapshot()
        by, within = body.get("by"), body.get("within") or {}
        if by not in drill.KEYS or not isinstance(within, dict) or not all(
                k in WITHIN and isinstance(v, str) for k, v in within.items()):
            raise ApiError(422, "BAD_BODY", "Pick a level and an item from the case.")
        if case["data_version"] != _version(conn):
            raise ApiError(409, "DATA_CHANGED", "New data has loaded since this case ran. Press Run again to open this level.")
        ran_with = [(e["from"], e["to"], e["name"]) for e in (case["result"] or {}).get("events", [])]
        return run_mod.open_level(conn, _scope_from(case["scope"], conn), by, within, ran_with)

    @app.get("/api/v1/rca/unread")
    @guard("page:rca")
    def rca_unread():
        return {"open": store.unread(_cases())}

    @app.post("/api/v1/rca/cases/<int:cid>/status")
    @guard("page:rca")
    def rca_status(cid):
        body, case = _body(), _get(cid)
        to, was = body.get("to"), body.get("was")
        if not all(isinstance(v, str) and v in store.STATUS for v in (to, was)):
            raise ApiError(422, "BAD_BODY", "Pick open, in review or closed.")
        if case["status"] == was and to == "closed" and case["follow"]["cause"] is None:
            raise ApiError(422, "NO_CAUSE", "Save the real cause first, then close the case.")
        if not store.set_status(_cases(), cid, to, was, g.user["username"], _cfg().clock()):
            raise ApiError(409, "CHANGED", "Someone else changed the status of this case. Open it again to see the latest.")
        _audit("rca_status", detail=f"case={cid}, {was} to {to}")
        return store.follow(_cases(), cid)

    @app.post("/api/v1/rca/cases/<int:cid>/notes")
    @guard("page:rca")
    def rca_note(cid):
        body, _ = _body(), _get(cid)
        kind, verdict = body.get("kind"), body.get("verdict")
        if kind not in ("note", "cause"):
            raise ApiError(422, "BAD_BODY", "Send a note or a real cause.")
        text = _text(body, "text", 1000, "The real cause" if kind == "cause" else "The note")
        if kind == "cause" and verdict not in ("useful", "wrong", "none"):      # none: there was no likely reason
            raise ApiError(422, "BAD_BODY", "Say if the likely reason was useful or wrong, or that there was none.")
        store.add_note(_cases(), cid, g.user["username"], _cfg().clock(), kind, text, verdict if kind == "cause" else None)
        _audit("rca_note", cid)
        return store.follow(_cases(), cid)

    @app.post("/api/v1/rca/cases/<int:cid>/actions")
    @guard("page:rca")
    def rca_action_add(cid):
        body, case = _body(), _get(cid)
        store.add_action(_cases(), cid, _text(body, "action", 300, "The action"), _text(body, "owner", 60, "The owner"), _due(body, case),
                         g.user["username"], _cfg().clock())
        _audit("rca_action_added", cid)
        return store.follow(_cases(), cid)

    @app.post("/api/v1/rca/cases/<int:cid>/actions/<int:aid>")
    @guard("page:rca")
    def rca_action_done(cid, aid):
        done, action = _body().get("done"), _action(_get(cid), aid)
        if not isinstance(done, bool):
            raise ApiError(422, "BAD_BODY", "Send done as true or false.")
        store.set_action_done(_cases(), action["id"], done)
        _audit("rca_action_done", detail=f"case={cid}, action={aid}, done={done}")
        return store.follow(_cases(), cid)

    @app.delete("/api/v1/rca/cases/<int:cid>/actions/<int:aid>")
    @guard("page:rca")
    def rca_action_remove(cid, aid):
        store.remove_action(_cases(), cid, _action(_get(cid), aid), g.user["username"], _cfg().clock())
        _audit("rca_action_removed", detail=f"case={cid}, action={aid}")
        return store.follow(_cases(), cid)

    @app.post("/api/v1/rca/cases/<int:cid>/actions/<int:aid>/recheck")
    @guard("page:rca")
    def rca_action_recheck(cid, aid):
        case = _get(cid)
        action, conn = _action(case, aid), _snapshot()
        store.save_recheck(_cases(), aid, _recheck(conn, case, action))
        _audit("rca_recheck", detail=f"case={cid}, action={aid}")
        return store.follow(_cases(), cid)

    @app.get("/api/v1/rca/alerts")
    @guard("page:rca")
    def rca_alerts():
        return _alerts()

    @app.post("/api/v1/rca/alerts")
    @guard("admin")
    def rca_alerts_switch():
        on = _body().get("on")
        if not isinstance(on, bool):
            raise ApiError(422, "BAD_BODY", "Send on as true or false.")
        store.set_alerts(_cases(), on)
        _audit("rca_alerts", detail="on" if on else "off")
        return _alerts()

    @app.post("/api/v1/rca/events")
    @guard("admin")
    def rca_event_add():
        a, b, name = _event(_body())
        if len(store.list_events(_cases())) >= EVENTS_MAX:
            raise ApiError(422, "BAD_EVENT", f"There are already {EVENTS_MAX} events. Remove an old one first.")
        store.add_event(_cases(), a, b, name, g.user["username"], _cfg().clock())
        _audit("rca_event_added", detail=f"{name}, {a} to {b}")
        return _alerts()

    @app.delete("/api/v1/rca/events/<int:eid>")
    @guard("admin")
    def rca_event_remove(eid):
        if not store.delete_event(_cases(), eid):
            raise ApiError(404, "NOT_FOUND", "No such event.")
        _audit("rca_event_removed", detail=f"event={eid}")
        return _alerts()
