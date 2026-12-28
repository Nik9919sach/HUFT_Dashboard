"""Move the biggest table of the small copy into a file of its own (used by deploy/build.py).

Online only a little temporary space is there for unpacking. The table with every listed product
(about half the data) is therefore read straight from the package, and only the rest is unpacked.
Plain sqlite3, so it runs in the build step."""
import sqlite3
from pathlib import Path

TABLE = "fact_listed_c"


def split(db, other):
    Path(other).unlink(missing_ok=True)
    conn = sqlite3.connect(db)
    try:
        conn.execute("ATTACH ? AS out", (str(other),))
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE name=?", (TABLE,)).fetchone()[0]
        view = conn.execute("SELECT sql FROM sqlite_master WHERE name='fact_listed'").fetchone()[0]
        conn.execute(sql.replace(f"CREATE TABLE {TABLE}", f"CREATE TABLE out.{TABLE}", 1))
        conn.execute(f"INSERT INTO out.{TABLE} SELECT * FROM main.{TABLE}")
        conn.execute("CREATE TABLE out.listed_view(sql TEXT)")       # what api/db.py needs to join the two again
        conn.execute("INSERT INTO out.listed_view VALUES(?)",
                     (view.replace("CREATE VIEW", "CREATE TEMP VIEW", 1).replace(f"FROM {TABLE}", f"FROM listed.{TABLE}", 1),))
        a, b = (conn.execute(f"SELECT COUNT(*) FROM {d}.{TABLE}").fetchone()[0] for d in ("main", "out"))
        if a != b:
            raise SystemExit("The split lost rows")
        conn.execute("DROP VIEW main.fact_listed")
        conn.execute(f"DROP TABLE main.{TABLE}")
        conn.commit()
        conn.execute("DETACH out")
        conn.execute("VACUUM")
    finally:
        conn.close()
