"""Tables held in memory are read in pieces: the same arrays as reading them whole, in far less memory."""
import sqlite3
import tracemalloc

import numpy as np

from api import metrics as M

SQL = "SELECT d, p, c, a, b FROM t ORDER BY d, p, c"


def table(n):
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE t(d TEXT, p TEXT, c TEXT, a REAL, b INTEGER)")
    conn.executemany("INSERT INTO t VALUES(?,?,?,?,?)", ((f"2026-{i % 12 + 1:02d}-01", "zZa"[i % 3], f"City {i % 97}",
                                                         None if i % 50 == 0 else i / 7, i) for i in range(n)))
    return conn


def test_reading_in_pieces_gives_the_same_part(monkeypatch):
    monkeypatch.setattr(M, "READ_ROWS", 700)
    conn = table(5000)
    old, new = M._Part(conn.execute(SQL).fetchall(), 2), M._Part.read(conn.execute(SQL), 2)
    assert (old.dv, old.pv, old.cv, old.pidx, old.cidx) == (new.dv, new.pv, new.cv, new.pidx, new.cidx)
    for k in ("vals", "d", "p", "c"):
        np.testing.assert_array_equal(getattr(old, k), getattr(new, k))
    assert old.keys == new.keys


def test_an_empty_table_reads_as_empty():
    conn = table(0)
    old, new = M._Part([], 2), M._Part.read(conn.execute(SQL), 2)
    assert len(new) == 0 and new.vals.shape == old.vals.shape and new.dv == []
    assert len(new.between("2026-01-01", "2026-12-31")) == 0


def test_reading_in_pieces_needs_far_less_memory():
    conn = table(150_000)
    tracemalloc.start()
    M._Part(conn.execute(SQL).fetchall(), 2)
    whole = tracemalloc.get_traced_memory()[1]
    tracemalloc.reset_peak()
    M._Part.read(conn.execute(SQL), 2)
    pieces = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert pieces < whole / 3
