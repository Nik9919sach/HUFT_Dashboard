"""Copy what people saved (accounts, RCA cases, notes, actions, events) between the laptop and the online database.

    python scripts/copy_saved_data.py up     config.toml      laptop -> online, once, into empty tables
    python scripts/copy_saved_data.py down   some/folder      online -> auth.db and rca.db in that folder (a backup)

Asks for the online address, or reads it from the environment variable DATABASE_URL. Open sign-ins are not copied."""
import getpass
import os
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from api import db as dbmod           # noqa: E402
from api import pg                    # noqa: E402
from api.rca import store             # noqa: E402

AUTH = ("users", "audit")
RCA = ("cases", "case_runs", "settings", "events", "case_notes", "case_actions", "checks")     # parents first


def _copy(src, dst, table):
    rows = src.execute(f"SELECT * FROM {table}").fetchall()
    if rows:
        cols = rows[0].keys()
        dst.executemany(f"INSERT INTO {table}({', '.join(cols)}) VALUES({', '.join('?' * len(cols))})", [tuple(r) for r in rows])
    return len(rows)


def up(auth_db, rca_db, url):
    online, auth, rca = pg.open_pg(url), dbmod.open_auth(auth_db), store.open_rca(rca_db)
    try:
        full = [t for t in AUTH + RCA if online.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone()]
        if full:
            sys.exit("The online database already holds data in: " + ", ".join(full) + ". Nothing was copied.")
        with online:            # all or nothing
            counts = {t: _copy(auth if t in AUTH else rca, online, t) for t in AUTH + RCA}
            for t in pg.WITH_ID:        # new rows carry on after the copied numbers
                online.execute(f"SELECT setval(pg_get_serial_sequence('huft.{t}', 'id'), (SELECT COALESCE(MAX(id), 0) + 1 FROM {t}), false)")
        return counts
    finally:
        for c in (online, auth, rca):
            c.close()


def down(url, folder):
    folder = Path(folder)
    if any((folder / n).exists() for n in ("auth.db", "rca.db")):
        sys.exit(f"{folder} already holds a backup. Give a new folder.")
    online, auth, rca = pg.open_pg(url), dbmod.open_auth(str(folder / "auth.db")), store.open_rca(str(folder / "rca.db"))
    try:
        counts = {}
        for conn, tables in ((auth, AUTH), (rca, RCA)):
            with conn:
                counts |= {t: _copy(online, conn, t) for t in tables}
        return counts
    finally:
        for c in (online, auth, rca):
            c.close()


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("up", "down"):
        sys.exit(__doc__)
    address = (os.environ.get("DATABASE_URL") or getpass.getpass("Paste the online database address (it stays hidden), then Enter: ")).strip().strip('"')
    if not pg.is_pg(address):
        sys.exit("That is not a database address. It starts with postgresql://")
    if sys.argv[1] == "up":
        from api.config import load
        cfg = load(sys.argv[2])
        done = up(cfg.auth_db, cfg.rca_db, address)
    else:
        done = down(address, sys.argv[2])
    print("Copied: " + ", ".join(f"{t} {n}" for t, n in done.items()))
