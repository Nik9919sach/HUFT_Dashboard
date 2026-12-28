"""The online copy of the dashboard (Vercel): fixed data, read-only, one admin sign-in.

Every module runs as on the PC (Home, Trends, Supply, RCA), from a database built ahead and
shipped with the code (scripts/build_vercel_folder.py). There is no engine, so Settings, Run now
and the daily run are off. The service keeps nothing between restarts except the shipped data:
sign-in records and saved RCA cases live in /tmp and start empty after a restart.

Settings come from environment variables (set them in the Vercel project, never in code):
  HUFT_ADMIN_PASSWORD   the admin's password (10+ characters). Without it nobody can sign in.
  HUFT_ADMIN_USER       the admin's username (default admin)
  HUFT_DATA_DB          the shipped database (default data/huft.db next to the code)
  HUFT_STATE_DIR        where auth.db and rca.db go (default /tmp/huft)

The cookie key is worked out from the password, so every copy of the service accepts the same
sign-in, and changing the password signs everybody out.
"""
import base64
import hashlib
import logging
import os
import time
from pathlib import Path

from . import db as dbmod
from .app import create_app
from .auth import store
from .config import Config

log = logging.getLogger("huft.online")
ROOT = Path(__file__).resolve().parent.parent
MIN_PASSWORD = 10


def cookie_key(password):
    raw = hashlib.scrypt(password.encode(), salt=b"huft-online-cookie-key", n=2 ** 14, r=8, p=1, dklen=32)
    return base64.urlsafe_b64encode(raw)


def seed_admin(auth_db, username, password, now):
    """Make sure the admin exists with this password. Safe to call on every start."""
    conn = dbmod.open_auth(auth_db)
    try:
        user = store.get_user_by_name(conn, username)
        if user is None:
            store.create_user(conn, username, password, role="admin", now=now)
        elif not store.verify_password(password, user["pw_hash"]):
            store.set_password(conn, user["id"], password, must_change=False)
    finally:
        conn.close()


def make_config(env=None):
    env = os.environ if env is None else env
    password = env.get("HUFT_ADMIN_PASSWORD", "")
    state = Path(env.get("HUFT_STATE_DIR", "/tmp/huft"))
    state.mkdir(parents=True, exist_ok=True)
    cfg = Config(
        data_db=env.get("HUFT_DATA_DB", str(ROOT / "data" / "huft.db")),
        auth_db=str(state / "auth.db"),
        rca_db=str(state / "rca.db"),
        # Without a password nobody can sign in; the key then only needs to be valid.
        secret_key=cookie_key(password or os.urandom(16).hex()),
        secure_cookie=env.get("HUFT_SECURE_COOKIE", "1") != "0",
        site_dir=str(ROOT / "site"),
        cookie_sessions=True,
    )
    if len(password) >= MIN_PASSWORD:
        seed_admin(cfg.auth_db, env.get("HUFT_ADMIN_USER", "admin").strip().lower(), password, time.time())
    else:
        log.error("HUFT_ADMIN_PASSWORD is missing or shorter than %d characters: nobody can sign in.",
                  MIN_PASSWORD)
    return cfg


def make_app(env=None):
    cfg = make_config(env)
    app = create_app(cfg)          # no engine: Settings answers "not connected", nothing writes the data
    try:                           # read the day totals now, so the first click does not wait for it
        from . import insights, metrics  # noqa: F401  (insights adds its table to warm)
        conn = dbmod.open_data_ro(cfg.data_db)
        try:
            metrics.warm(conn)
        finally:
            conn.close()
    except Exception as exc:  # noqa: BLE001  (the first click then reads it, or says data is missing)
        log.warning("could not read the data ahead: %s", exc)
    return app
