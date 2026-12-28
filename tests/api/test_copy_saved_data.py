"""Accounts and cases go up to the online database and come back down as a backup, with nothing lost."""
import os
import sqlite3

import pytest

from api import db as dbmod
from api.auth import store as users
from api.rca import store
from scripts import copy_saved_data as copy

needs_pg = pytest.mark.skipif(not os.environ.get("HUFT_TEST_PG"), reason="needs a throwaway Postgres (HUFT_TEST_PG)")


@pytest.fixture
def laptop(tmp_path):
    auth, rca = str(tmp_path / "l" / "auth.db"), str(tmp_path / "l" / "rca.db")
    conn = dbmod.open_auth(auth)
    users.create_user(conn, "admin", "a-long-password", role="admin", now=5.5)
    users.create_session(conn, 1, 6.0)
    conn.close()
    conn = store.open_rca(rca)
    for n in range(3):
        store.add_case(conn, {"from": "2027-03-23", "to": "2027-03-29"}, f"Case {n}", "admin", 7.25, (5, None, "failed"))
    with conn:
        conn.execute("DELETE FROM case_runs WHERE case_id=2")
        conn.execute("DELETE FROM cases WHERE id=2")          # a gap in the numbers stays a gap
    store.add_note(conn, 3, "admin", 8.0, "cause", "Late dispatch \u2013 Pune 100%?", "useful")
    store.add_action(conn, 3, "Chase POs", "Asha", "2027-04-01", "admin", 9.0)
    conn.close()
    return auth, rca


@needs_pg
def test_up_and_down_keep_every_row(laptop, saved_db, tmp_path):
    copy.up(*laptop, saved_db)
    conn = store.open_rca(saved_db)
    assert store.get_case(conn, 3)["follow"]["cause"]["text"] == "Late dispatch \u2013 Pune 100%?"
    assert store.add_case(conn, {"from": "2027-03-23", "to": "2027-03-29"}, "New", "admin", 1.0, (5, None, "x")) == 4
    conn.close()
    back = tmp_path / "back"
    copy.down(saved_db, back)
    for before, after, tables in ((laptop[0], back / "auth.db", ["users"]), (laptop[1], back / "rca.db", ["case_notes", "case_actions", "events"])):
        for t in tables:
            assert sqlite3.connect(before).execute(f"SELECT * FROM {t}").fetchall() == sqlite3.connect(after).execute(f"SELECT * FROM {t}").fetchall()
    assert sqlite3.connect(back / "auth.db").execute("SELECT COUNT(*) FROM sessions").fetchone() == (0,)     # sign-ins are not copied


@needs_pg
def test_going_up_twice_is_refused(laptop, saved_db):
    copy.up(*laptop, saved_db)
    with pytest.raises(SystemExit, match="already"):
        copy.up(*laptop, saved_db)
