"""Shows how many sales days have reached each step, from Drive to the dashboard page.

    python -m scripts.where_are_the_days            (reads config.toml in the project folder)

1. Files the last runs loaded or turned down, by day folder (the engine's own record).
2. Sales files copied into the engine's data folder.
3. Sales days in the rebuilt numbers (site/summaries/sales.json).
4. Sales days in the database the dashboard reads ([api] data_db in config.toml).
The first step where the count drops is where the days stop. Reads only; changes nothing.
"""
import collections
import re
import sqlite3
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DAY = re.compile(r"(20\d\d-\d\d-\d\d)")


def span(days):
    days = sorted(days)
    return f"{len(days)} days" + (f", {days[0]} to {days[-1]}" if days else "")


def main():
    cfg_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "config.toml"
    raw = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
    base = cfg_path.parent
    where = lambda v: Path(v) if Path(v).is_absolute() else base / v  # noqa: E731
    eng, api = raw.get("engine", {}), raw.get("api", {})
    data_dir, out_dir = where(eng.get("data_dir", "data")), where(eng.get("out_dir", "site/summaries"))
    state_db, dash_db = where(eng.get("db_path", "engine/state.db")), where(api.get("data_db", "huft.db"))
    print(f"config: {cfg_path}\n")

    # 1. the engine's record
    if state_db.exists():
        c = sqlite3.connect(f"file:{state_db.as_posix()}?mode=ro", uri=True)
        folders = c.execute("SELECT label, kind, ref, paused, removed FROM folders").fetchall()
        print("1. Linked folders:")
        for label, kind, ref, paused, removed in folders:
            print(f"   - {label} ({kind}: {ref}){' PAUSED' if paused else ''}{' REMOVED' if removed else ''}")
        rows = c.execute("SELECT f.name, f.outcome, f.reason FROM files f WHERE f.id IN "
                         "(SELECT MAX(id) FROM files GROUP BY folder_id, file_id)").fetchall()
        by = collections.defaultdict(set)
        reasons = collections.Counter()
        for name, outcome, reason in rows:
            m = DAY.search(name or "")
            if m:
                by[outcome].add(m.group(1))
            if outcome != "loaded":
                reasons[reason or outcome] += 1
        print(f"   Day folders with files loaded: {span(by['loaded'])}")
        for outcome, days in by.items():
            if outcome != "loaded":
                print(f"   Day folders with files '{outcome}': {span(days)}")
        for why, n in reasons.most_common(5):
            print(f"   {n} files not loaded: {why}")
        runs = c.execute("SELECT started, finished, loaded, not_loaded, error FROM runs ORDER BY id DESC LIMIT 3").fetchall()
        print("   Last runs: " + ("none" if not runs else ""))
        for s, f, lo, nl, e in runs:
            print(f"   - started {s}, finished {f}, loaded {lo}, not loaded {nl}" + (f", problem: {e}" if e else ""))
        flag = c.execute("SELECT value FROM flags WHERE name='needs_rebuild'").fetchone()
        print(f"   Rebuild still waiting: {'yes' if flag and flag[0] else 'no'}")
        c.close()
    else:
        print(f"1. No engine record at {state_db}: no run has happened with this config.")

    # 2. copied sales files
    inbox = data_dir / "inbox" / "sales"
    files = sorted([*inbox.glob("*.csv"), *inbox.glob("*.csv.gz")]) if inbox.exists() else []
    print(f"\n2. Sales files in {inbox}: {len(files)}")

    # 3. rebuilt numbers
    sales = out_dir / "sales.json"
    if sales.exists():
        from api import build_db
        days = {str(r["date"])[:10] for r in build_db._records(sales)}
        print(f"\n3. Rebuilt numbers ({sales}, saved {_mtime(sales)}): {span(days)}")
    else:
        print(f"\n3. No rebuilt numbers at {sales}")

    # 4. the dashboard's database
    if dash_db.exists():
        c = sqlite3.connect(f"file:{dash_db.as_posix()}?mode=ro", uri=True)
        days = [r[0] for r in c.execute("SELECT DISTINCT date FROM rollup_sales_day")]
        print(f"\n4. Dashboard database ({dash_db}, saved {_mtime(dash_db)}): {span(days)}")
        c.close()
    else:
        print(f"\n4. No dashboard database at {dash_db}")
    print("\nThe page shows what step 4 holds. Restart python -m api.serve if you changed data_db.")


def _mtime(p):
    import datetime
    return datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%d %b %H:%M")


if __name__ == "__main__":
    main()
