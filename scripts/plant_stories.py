"""Make test data with planted stories and load it into its own database.

    python -m scripts.plant_stories --days "G:/My Drive/HUFT_Test_Data_Client" --map D:/HUFT_data --out data/stories

--days  the folder with one folder per day in the client's layout. It is only read.
--map   a folder with HUFT_Warehouse_City_Map*.xlsx. It is only read.
--out   a new folder. It gets days/ (the changed day folders), data/ (the engine's data folder) and
        huft.db. Nothing here touches the live database.

The stories and what each should be explained by: pipeline/generator/stories.py, and
days/.answers/planted_stories.csv.
"""
import argparse
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from api import build_db, build_supply  # noqa: E402
from engine import loader  # noqa: E402
from pipeline import build as pipeline_build  # noqa: E402
from pipeline import client_format as cf  # noqa: E402
from pipeline import supply_history  # noqa: E402
from pipeline.generator import stories  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", required=True)
    ap.add_argument("--map", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--from", dest="first", default="2026-10-26")
    ap.add_argument("--until", dest="last", default="2026-12-29")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    out, began = Path(args.out), time.perf_counter()
    days, data, db = out / "days", out / "data", out / "huft.db"

    def say(text):
        print(f"[{time.perf_counter() - began:4.0f} s] {text}", flush=True)

    if data.exists() or db.exists():
        sys.exit(f"{out} already has data. Give a new folder.")
    answers = stories.plant(args.days, days, stories.STORIES, supply_history.warehouses(args.map), args.first, args.last, args.workers)
    say("Stories written\n" + answers[["event", "platform", "city", "likely_reason"]].to_string(index=False))

    data.mkdir(parents=True)
    folders = [d for d in sorted(days.iterdir()) if d.is_dir() and not d.name.startswith(".")]
    for d in folders:
        loader.install(d / cf.CLIENT_SALES_FILE, "category_offtake_share", cf.CLIENT_SALES_FILE, data, datetime.fromisoformat(d.name))
        for card in d.glob(stories.SCORECARD):
            shutil.copyfile(card, data / card.name)
    for path in folders[-1].iterdir():
        if path.name != cf.CLIENT_SALES_FILE:
            shutil.copyfile(path, data / path.name)
    for path in Path(args.map).glob("HUFT_Warehouse_City_Map*.xlsx"):
        shutil.copyfile(path, data / path.name)
    shutil.copyfile(days / stories.LABEL, data / stories.LABEL)
    say("Data folder filled")
    pipeline_build.build(data, out / "summaries")
    say("Numbers built")
    build_db.build(out / "summaries", db)
    say("Sales in the database")
    say(f"Supply in the database: {build_supply.fill(data, db, history=days)}")


if __name__ == "__main__":
    main()
