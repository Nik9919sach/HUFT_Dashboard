"""Users, sessions, login attempts and the audit log, all in auth.db."""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3

ROLES = ("viewer", "admin")
PAGES = ("home", "trends", "rca", "settings")
DEFAULT_PAGES = {"viewer": ["home", "trends", "rca"], "admin": list(PAGES)}
_NAME = re.compile(r"^[a-z0-9._-]{3,40}$")
_N, _R, _P = 2 ** 14, 8, 1


def hash_password(pw):
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${salt.hex()}${h.hex()}"


def verify_password(pw, stored):
    try:
        _, n, r, p, salt, h = stored.split("$")
        got = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(got.hex(), h)
    except Exception:
        return False


_DUMMY = hash_password("not-a-real-password")


def burn_time():
    """Run a hash for unknown users so a wrong user takes as long as a wrong password."""
    verify_password("x", _DUMMY)


def new_password():
    return secrets.token_urlsafe(12)


# ---- users ---------------------------------------------------------------
def _check_pages(pages, role):
    pages = DEFAULT_PAGES[role] if pages is None else pages
    if not isinstance(pages, list) or any(p not in PAGES for p in pages):
        raise ValueError(f"pages must be a list from {list(PAGES)}")
    return sorted(set(pages), key=PAGES.index)


def create_user(conn, username, password, role="viewer", pages=None, must_change=False, now=0.0):
    username = (username or "").strip().lower() if isinstance(username, str) else ""
    if not _NAME.match(username):
        raise ValueError("Username must be 3-40 letters, digits, dot, dash or underscore")
    if role not in ROLES:
        raise ValueError(f"Role must be one of {list(ROLES)}")
    pages = _check_pages(pages, role)
    try:
        cur = conn.execute(
            "INSERT INTO users(username,pw_hash,role,pages,must_change,created_at) VALUES(?,?,?,?,?,?)",
            (username, hash_password(password), role, json.dumps(pages), int(must_change), now))
    except sqlite3.IntegrityError:
        raise ValueError("That username is already taken")
    conn.commit()
    return cur.lastrowid


def public_user(row):
    return {"id": row["id"], "username": row["username"], "role": row["role"],
            "pages": json.loads(row["pages"]), "disabled": bool(row["disabled"]),
            "must_change": bool(row["must_change"]), "created_at": row["created_at"]}


def get_user_by_name(conn, username):
    return conn.execute("SELECT * FROM users WHERE username=?", ((username or "").lower(),)).fetchone()


def get_user(conn, uid):
    return conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()


def list_users(conn):
    return [public_user(r) for r in conn.execute("SELECT * FROM users ORDER BY username")]


def update_user(conn, uid, role=None, pages=None, disabled=None):
    u = get_user(conn, uid)
    if u is None:
        raise LookupError("No such user")
    new_role = u["role"] if role is None else role
    if new_role not in ROLES:
        raise ValueError(f"Role must be one of {list(ROLES)}")
    new_pages = _check_pages(pages if pages is not None else (
        json.loads(u["pages"]) if role is None else None), new_role)
    conn.execute("UPDATE users SET role=?, pages=?, disabled=? WHERE id=?",
                 (new_role, json.dumps(new_pages), int(u["disabled"] if disabled is None else disabled), uid))
    conn.commit()


def set_password(conn, uid, password, must_change):
    conn.execute("UPDATE users SET pw_hash=?, must_change=? WHERE id=?",
                 (hash_password(password), int(must_change), uid))
    conn.commit()


# ---- sessions ------------------------------------------------------------------
def create_session(conn, uid, now):
    sid, csrf = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    conn.execute("INSERT INTO sessions(id,user_id,csrf,created_at,last_seen) VALUES(?,?,?,?,?)",
                 (sid, uid, csrf, now, now))
    conn.commit()
    return sid, csrf


SEEN_EVERY = 15


def live_session(conn, sid, now, idle, absolute):
    """Returns (session, user) if the session is still valid, and counts this call as use."""
    s = conn.execute("SELECT * FROM sessions WHERE id=?", (sid,)).fetchone()
    if s is None or s["revoked"] or now - s["last_seen"] > idle or now - s["created_at"] > absolute:
        return None
    u = get_user(conn, s["user_id"])
    if u is None or u["disabled"]:
        return None
    # Count the call as use, but write it down at most once every SEEN_EVERY seconds: with many
    # people clicking, a write per call queues every call behind the others on one file. The idle
    # limit is 30 minutes, so a few seconds of slack changes nothing for the user.
    if now - s["last_seen"] >= SEEN_EVERY:
        conn.execute("UPDATE sessions SET last_seen=? WHERE id=?", (now, sid))
        conn.commit()
    return s, u


def adopt_session(conn, payload, now):
    """Online copy only (Config.cookie_sessions): a sign-in made on another copy of the service.
    Writes it into this copy's auth.db from the sealed cookie, unless this copy knows the session
    already (for example signed out here). True if it was written."""
    sid, uid, csrf, at = payload.get("sid"), payload.get("uid"), payload.get("csrf"), payload.get("at")
    if not (isinstance(sid, str) and isinstance(uid, int) and isinstance(csrf, str)
            and isinstance(at, (int, float))):
        return False
    if conn.execute("SELECT 1 FROM sessions WHERE id=?", (sid,)).fetchone() is not None:
        return False
    if get_user(conn, uid) is None:
        return False
    conn.execute("INSERT INTO sessions(id,user_id,csrf,created_at,last_seen) VALUES(?,?,?,?,?)",
                 (sid, uid, csrf, at, now))
    conn.commit()
    return True


def revoke_session(conn, sid):
    conn.execute("UPDATE sessions SET revoked=1 WHERE id=?", (sid,))
    conn.commit()


def revoke_user_sessions(conn, uid, except_sid=None):
    conn.execute("UPDATE sessions SET revoked=1 WHERE user_id=? AND id IS NOT ?", (uid, except_sid))
    conn.commit()


# ---- login attempts ----------------------------------------------------------------
def record_attempt(conn, username, ip, ok, now):
    conn.execute("INSERT INTO attempts(ts,username,ip,ok) VALUES(?,?,?,?)", (now, username, ip, int(ok)))
    conn.commit()


def lockout_seconds_left(conn, username, ip, now, max_failures, window):
    """Seconds until sign-in is allowed again, or 0. Counts failures since the last good login.
    The address limit is 5x the user limit, because a whole office can share one address."""
    since = now - window
    last_ok = conn.execute("SELECT MAX(ts) FROM attempts WHERE username=? AND ok=1", (username,)).fetchone()[0]
    since_user = max(since, last_ok or 0)
    left = 0
    for where, arg, since_, limit in (("username", username, since_user, max_failures),
                                      ("ip", ip, since, max_failures * 5)):
        ts = [r[0] for r in conn.execute(
            f"SELECT ts FROM attempts WHERE {where}=? AND ok=0 AND ts>? ORDER BY ts", (arg, since_))]
        if len(ts) >= limit:
            left = max(left, ts[-limit] + window - now)
    return max(0, int(left) + (1 if left > 0 else 0))


# ---- audit ----------------------------------------------------------------------------
def audit(conn, event, now, username=None, ip=None, detail=None):
    conn.execute("INSERT INTO audit(ts,event,username,ip,detail) VALUES(?,?,?,?,?)",
                 (now, event, username, ip, detail))
    conn.commit()


def list_audit(conn, limit=200, username=None, since=None, until=None):
    q, args = "SELECT ts,event,username,ip,detail FROM audit WHERE 1=1", []
    for cond, v in (("username=?", username), ("ts>=?", since), ("ts<=?", until)):
        if v is not None:
            q += f" AND {cond}"
            args.append(v)
    q += " ORDER BY id DESC LIMIT ?"
    return [dict(r) for r in conn.execute(q, (*args, min(limit, 1000)))]
