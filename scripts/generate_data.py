"""Make synthetic daily HUFT files from the real 1 Oct files.

    python scripts/generate_data.py --days 7
    python scripts/generate_data.py --days 30 --drive "G:/My Drive/HUFT_Generated_Data"

Writes one folder per day into --out (default data/generated, kept out of Git).
Each day is written in the client's layout (Dec 2026): one "QC Category Offtake & Share - All
Platforms.csv" in place of the four offtake files, the product master and the category size file.
--huft-only keeps only HUFT's rows in it (about 13 MB a day, same dashboard numbers); --full-days 1,2,3
keeps every brand on those days, for speed tests. --layout old writes the seven old files instead.
With --drive, the day folders are also copied to that folder (Google Drive for desktop
then uploads them). Same --seed gives the same files every time.

Adding days after the ones you already have (Dec 2026: 30 Dec 2026 to 31 May 2027, straight into
the folder the dashboard reads):

    python scripts/generate_data.py --until 2027-05-31 --from 2026-12-30 --huft-only --out "G:/My Drive/HUFT_Test_Data_Client"

Every day from 1 Oct is worked out again, so stock and POs carry on with no gap, but only days from
--from are written. Days already in --out are never touched: the run stops before it starts if a
day from --from on already has a sales file there (--overwrite to write them again). Odd events
after 29 Dec (sale days, stock outs, new SKU, bad files and more, pipeline/generator/events.py) are
listed in --out/.answers/test_data_events.csv. --no-events leaves them out.

Adding the made-up Blinkit stock file (Dec 2026) to day folders you already have, and nothing else:

    python scripts/generate_data.py --until 2027-05-31 --huft-only --blinkit-stock-only --out "G:/My Drive/HUFT_Test_Data_Client"

It works every day out again from 1 Oct and writes only "Blinkit Inventory Dump.csv" into each day
folder. Every other file stays as it is. Use the same --seed (and --no-events, if you used it) as the
run that made the folders.
"""
import argparse
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import generator  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", default="2026-10-01", help="first day, the real day (default 2026-10-01)")
    ap.add_argument("--days", type=int, default=7, help="number of days (default 7)")
    ap.add_argument("--seed", type=int, default=42, help="random seed (default 42)")
    ap.add_argument("--data", default=str(ROOT / "data"), help="folder with the real files")
    ap.add_argument("--out", default=str(ROOT / "data" / "generated"), help="where to write the day folders")
    ap.add_argument("--drive", default=None, help="optional folder to copy the day folders to")
    ap.add_argument("--layout", choices=["client", "old"], default="client", help="file layout (default client)")
    ap.add_argument("--huft-only", action="store_true", help="only HUFT's rows in the sales file")
    ap.add_argument("--full-days", default="", help="day numbers that keep every brand, e.g. 1,2,3")
    ap.add_argument("--until", default=None, help="last day, e.g. 2027-05-31 (in place of --days)")
    ap.add_argument("--from", dest="write_from", default=None,
                    help="first day to write, e.g. 2026-12-30; earlier days are worked out but not written")
    ap.add_argument("--overwrite", action="store_true", help="write days from --from again even if they are in --out")
    ap.add_argument("--no-events", action="store_true", help="leave out the odd events after 29 Dec")
    ap.add_argument("--blinkit-stock-only", action="store_true",
                    help="write only the Blinkit stock file into day folders you already have")
    args = ap.parse_args()

    import pandas as pd
    if args.until:
        args.days = (pd.Timestamp(args.until) - pd.Timestamp(args.start)).days + 1
    first = pd.Timestamp(args.write_from or args.start)
    last = pd.Timestamp(args.start) + pd.Timedelta(days=args.days - 1)
    if first > last:
        sys.exit("--from is after the last day")
    out_dir = Path(args.out)
    if out_dir.exists() and not args.overwrite and not args.blinkit_stock_only:
        have = [d.strftime("%Y-%m-%d") for d in pd.date_range(first, last)
                if any((out_dir / d.strftime("%Y-%m-%d")).glob("*.csv"))]
        if have:
            sys.exit(f"{len(have)} of these days are already in {out_dir} (first {have[0]}). "
                     "Nothing was written. Use --overwrite to write them again.")

    began = time.time()
    full = tuple(int(x) for x in args.full_days.split(",") if x.strip())
    n_write = (last - first).days + 1

    def progress(date, written):
        if written:
            done = (date - first).days + 1
            spent = time.time() - began
            print(f"{date:%Y-%m-%d} written ({done} of {n_write}, {spent / 60:.0f} min so far)", flush=True)
        elif date.day == 1 or date == first - pd.Timedelta(days=1):
            print(f"{date:%Y-%m-%d} worked out, not written (days before --from)", flush=True)

    out = generator.generate(start=args.start, days=args.days, seed=args.seed, data_dir=args.data, out_dir=args.out,
                             layout=args.layout, huft_only=args.huft_only, full_days=full,
                             write_from=args.write_from, events=not args.no_events, on_day=progress,
                             blinkit_stock_only=args.blinkit_stock_only)
    print(f"Wrote {n_write} days to {out} in {(time.time() - began) / 60:.0f} min")

    if args.drive:
        drive = Path(args.drive)
        if not drive.exists():
            sys.exit(f"Drive folder not found: {drive}")
        for day in sorted(p for p in Path(out).iterdir() if p.is_dir()):
            shutil.copytree(day, drive / day.name, dirs_exist_ok=True)
        print(f"Copied the day folders to {drive}")


if __name__ == "__main__":
    main()
