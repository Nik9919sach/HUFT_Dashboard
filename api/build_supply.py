"""Fill the supply tables of huft.db: PO lines, HUFT's dispatch and the confirmed warehouses.

Runs after api/build_db.py on every engine run. By hand:
    python -m api.build_supply <data folder> <huft.db>

- fact_supply_line: one row per PO, warehouse and product. A newer file updates a line. A line is
  never dropped when a newer file no longer has it, because each new dump only holds recent POs.
- fact_dispatch: the B2B indent file holds about 14 days. The newest file replaces the days it holds
  and older days stay.
- A file that has not changed since the last run is not read again (supply_files).
- Everything is read first and written in one transaction, so a bad file changes nothing.
"""
import sys
import time
from collections import Counter
from pathlib import Path

from pipeline import supply_history as sh

from . import db as dbmod
from . import loader

GRN = {"zepto_grn", "instamart_grn"}
UPSERT = """
INSERT INTO fact_supply_line(platform, po_number, warehouse, item_id, po_date, grn_date, ordered, received, status, seen)
VALUES(?,?,?,?,?,?,?,?,?,?)
ON CONFLICT(platform, po_number, warehouse, item_id) DO UPDATE SET
  po_date=excluded.po_date, grn_date=COALESCE(excluded.grn_date, grn_date), ordered=excluded.ordered,
  received=excluded.received, status=excluded.status, seen=excluded.seen
WHERE excluded.seen >= seen"""


def _rows(frame):
    """Plain tuples, with None for a blank."""
    return frame.astype(object).where(frame.notna(), None).itertuples(index=False, name=None)


def _to_read(conn, data_dir):
    """The new and changed files. A GRN dump in use is also read again when anything else is new, so a
    PO line that arrives after its GRN still gets its date."""
    known = {n: (s, t) for n, s, t in conn.execute("SELECT name, size, mtime FROM supply_files")}
    files = []
    for kind, path in sh.find(data_dir):
        st, name = path.stat(), path.relative_to(data_dir).as_posix()
        files.append((kind, path, name, st.st_size, st.st_mtime_ns, known.get(name) != (st.st_size, st.st_mtime_ns)))
    any_new = any(f[-1] for f in files)
    return [f for f in files if f[-1] or (any_new and f[0] in GRN and f[1].parent == Path(data_dir))]


def _read(files):
    out = []
    for kind, path, *_rest in files:
        try:
            frame, as_of = sh.READ[kind](path)
        except Exception as exc:
            raise RuntimeError(f"The supply file {path.name} could not be read: {exc}") from exc
        if len(frame):
            out.append((kind, frame, as_of))
    return out


def _write_lines(conn, frame, as_of, spelling, stats):
    frame["warehouse"] = [spelling.get((p, w.upper()), w) for p, w in zip(frame["platform"], frame["warehouse"])]
    if frame["platform"].iloc[0] == "Blinkit":        # as in the warehouse map: we cannot tell which one is right
        two = frame.groupby(["po_number", "item_id"])["warehouse"].transform("nunique") > 1
        stats["two_warehouses"] += int(two.sum())
        frame = frame[~two]
    conn.executemany(UPSERT, ((*r, as_of) for r in _rows(frame[sh.LINE])))


def _write_dispatch(conn, frame, as_of, names):
    seen = dict(conn.execute("SELECT indent_date, MAX(seen) FROM fact_dispatch GROUP BY indent_date"))
    frame = frame[[seen.get(d, "") <= as_of for d in frame["indent_date"]]]
    conn.executemany("DELETE FROM fact_dispatch WHERE indent_date=?", [(d,) for d in frame["indent_date"].unique()])
    conn.executemany(
        "INSERT INTO fact_dispatch(platform, warehouse, item_id, indent_date, po_number, asked, delivered, status, "
        "stock_status, remark, seen) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        ((r[0], names.get((r[0], sh.short_name(r[1]))), *r[2:], as_of) for r in _rows(frame[sh.DISPATCH])))


def _short_names(conn):
    """{(platform, short name): warehouse}. A short name that fits two warehouses is not used."""
    found = conn.execute("SELECT platform, warehouse FROM fact_supply_line UNION SELECT platform, warehouse FROM dim_warehouse").fetchall()
    times = Counter((p, sh.short_name(w)) for p, w in found)
    return {(p, sh.short_name(w)): w for p, w in found if times[p, sh.short_name(w)] == 1}


def fill(data_dir, db_path):
    """Bring the supply tables up to date with the files. Returns counts, for the log and the tests."""
    data_dir = Path(data_dir)
    stats = {"files_read": 0, "two_warehouses": 0}
    conn = dbmod.open_data_rw(str(db_path))
    try:
        if 0 < conn.execute("PRAGMA user_version").fetchone()[0] < dbmod.DATA_VERSION:
            raise RuntimeError("This database has an older layout. Fill the sales first (api/build_db.py).")
        dbmod.init_data_schema(conn)
        files = _to_read(conn, data_dir)
        places, loaded = sh.warehouses(data_dir), _read(files)
        spelling = {(p, w.upper()): w for p, w, _c in places}
        conn.execute("BEGIN IMMEDIATE")
        try:
            if places:
                conn.execute("DELETE FROM dim_warehouse")
                conn.executemany("INSERT INTO dim_warehouse(platform, warehouse, city) VALUES(?,?,?)", places)
            for kind, frame, as_of in loaded:
                if kind not in GRN and kind != "indent":
                    _write_lines(conn, frame, as_of, spelling, stats)
            for kind, frame, _as_of in loaded:
                if kind in GRN:
                    conn.executemany("UPDATE fact_supply_line SET grn_date=? WHERE platform=? AND po_number=? AND item_id=? "
                                     "AND (grn_date IS NULL OR grn_date<?)",
                                     ((d, p, n, i, d) for p, n, i, d in _rows(frame)))
            names = _short_names(conn)
            for kind, frame, as_of in loaded:
                if kind == "indent":
                    _write_dispatch(conn, frame, as_of, names)
            # Where HUFT's name for the warehouse does not say which one it is, the PO does. Not for
            # Blinkit: Excel has rounded most of its PO numbers in the indent file.
            conn.execute("UPDATE fact_dispatch SET warehouse=(SELECT l.warehouse FROM fact_supply_line l WHERE "
                         "l.platform=fact_dispatch.platform AND l.po_number=fact_dispatch.po_number LIMIT 1) "
                         "WHERE warehouse IS NULL AND platform IN ('Zepto','Instamart')")
            for _kind, _path, name, size, mtime, new in files:
                stats["files_read"] += new
                conn.execute("INSERT OR REPLACE INTO supply_files(name, size, mtime) VALUES(?,?,?)", (name, size, mtime))
            if stats["files_read"]:
                loader._set(conn, "data_version", loader.data_version(conn) + 1)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        one = lambda sql: conn.execute(sql).fetchone()[0]
        stats.update(lines=one("SELECT COUNT(*) FROM fact_supply_line"), dispatch=one("SELECT COUNT(*) FROM fact_dispatch"),
                     dispatch_no_warehouse=one("SELECT COUNT(*) FROM fact_dispatch WHERE warehouse IS NULL"),
                     warehouses=one("SELECT COUNT(*) FROM dim_warehouse"))
        conn.execute("PRAGMA optimize")
    finally:
        conn.close()
    return stats


if __name__ == "__main__":
    t = time.perf_counter()
    print(fill(sys.argv[1], sys.argv[2]))
    print(f"Done in {time.perf_counter() - t:.1f} s")
