"""The Postgres side of the saved data: the SQL it sends, and that rows read like SQLite's."""
import re

import pytest

from api import pg
from api.auth import store as users
from api.config import Config


def test_marks_and_table_names():
    assert pg.translate("SELECT * FROM users WHERE id=?") == "SELECT * FROM huft.users WHERE id=%s"
    assert pg.translate("UPDATE sessions SET revoked=1 WHERE user_id=? AND id IS NOT ?") == \
        "UPDATE huft.sessions SET revoked=1 WHERE user_id=%s AND id IS DISTINCT FROM %s"
    assert "JOIN huft.case_runs r ON r.case_id" in pg.translate("FROM cases c JOIN case_runs r ON r.case_id = c.id")


def test_a_new_user_or_case_gives_its_id_back():
    assert pg.translate("INSERT INTO cases(title) VALUES(?)").endswith(" RETURNING id")
    assert "RETURNING" not in pg.translate("INSERT INTO checks(week, checked_at) VALUES(?,?)")


def test_every_table_is_locked_away_from_the_public_keys():
    sql = pg.schema_sql()
    made = set(re.findall(r"CREATE TABLE IF NOT EXISTS huft\.(\w+)", sql))
    assert made == set(pg.TABLES) and "CREATE TABLE IF NOT EXISTS " + "public" not in sql
    assert all(f"ALTER TABLE huft.{t} ENABLE ROW LEVEL SECURITY" in sql for t in pg.TABLES)
    assert not re.search(r"\bREAL\b", sql)          # 4 bytes in Postgres: times would lose their seconds


def test_one_address_serves_accounts_and_cases():
    c = Config(data_db="x", auth_db="postgresql://h/db", secret_key=b"k")
    assert c.rca_db == "postgresql://h/db"


def test_rows_read_by_name_and_number():
    row = type("R", (pg.Row,), {"names": ("id", "name")})((3, "nina"))
    assert row["name"] == row[1] == "nina" and dict(row) == {"id": 3, "name": "nina"}
    with pytest.raises(IndexError):
        row["missing"]


def test_accounts_work_and_a_taken_name_is_refused(cfg):
    from api import db as dbmod
    conn = dbmod.open_auth(cfg.auth_db)
    uid = users.create_user(conn, "mentor", "a-long-password", now=1_800_000_000.25)
    with pytest.raises(ValueError, match="taken"):
        users.create_user(conn, "mentor", "a-long-password", now=0)
    got = users.get_user(conn, uid)
    assert (got["username"], got["created_at"]) == ("mentor", 1_800_000_000.25)
    conn.close()
