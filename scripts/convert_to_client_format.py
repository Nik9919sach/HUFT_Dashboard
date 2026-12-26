"""Turn day folders of test data in the old layout into the client's layout (Dec 2026).

    python -m scripts.convert_to_client_format --src "G:/My Drive/HUFT_Generated_Data" --dst "G:/My Drive/HUFT_Test_Data_Client" --masters data

Each day folder in --src holds the four QC_Offtake_Fact files, QC_Product_Master.csv,
QC_Category_Size.csv and the supply files. The same day folder in --dst gets:

- one "QC Category Offtake & Share - All Platforms.csv" in the client's column order, joined from the
  four offtake files, the product master, that day's category size file and the city and state list
  (QC_City_State_Master.csv from --masters, as the day folders never carried it)
- every supply file copied as it is (PO, GRN, inventory dumps, scorecards, B2B indent)

The numbers do not change: the rows are the same rows, only the layout changes.
By default only HUFT's rows are kept (about 13 MB a day in place of about 110 MB), which gives the
same dashboard numbers, because every row carries its own category size. The first three days are
written with every brand, for speed tests on full-size files (--full-days to change, 0 for none).
--real-day 2026-10-01=<path> puts the client's own file in place of that day's join (full decimals,
so the 1 Oct check numbers are the client-file ones).

--src is only read, never changed. A day that is already in --dst is skipped unless --overwrite.
"""
import argparse
import shutil
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline import client_format as cf  # noqa: E402

OFFTAKE = [
    "QC_Offtake_Fact_Blinkit_Dog.csv",
    "QC_Offtake_Fact_Blinkit_Cat_and_Other.csv",
    "QC_Offtake_Fact_Zepto.csv",
    "QC_Offtake_Fact_Instamart.csv",
]
MASTER = "QC_Product_Master.csv"
SIZES = "QC_Category_Size.csv"
CITIES = "QC_City_State_Master.csv"
SALES_SIDE = set(OFFTAKE) | {MASTER, SIZES, CITIES, cf.CLIENT_SALES_FILE}


def _text(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8-sig")


def convert_day(day, out, cities, masters_dir, huft_only, real_file=None):
    """Write one day folder in the client's layout. Returns the sales file written."""
    out.mkdir(parents=True, exist_ok=True)
    target = out / cf.CLIENT_SALES_FILE
    tmp = target.with_name(target.name + ".part")
    if real_file is not None:
        if huft_only:
            frame = cf.read(real_file)
            frame[cf.is_huft(frame)].to_csv(tmp, index=False, lineterminator="\n")
        else:
            shutil.copyfile(real_file, tmp)
    else:
        missing = [n for n in OFFTAKE + [SIZES] if not (day / n).exists()]
        if missing:
            raise FileNotFoundError(f"{day.name}: {', '.join(missing)} missing")
        master_path = day / MASTER if (day / MASTER).exists() else Path(masters_dir) / MASTER
        offtake = pd.concat([_text(day / n) for n in OFFTAKE], ignore_index=True)
        frame = cf.to_client(offtake, _text(master_path), _text(day / SIZES), cities, huft_only=huft_only)
        frame.to_csv(tmp, index=False, lineterminator="\n")
    tmp.replace(target)
    for f in day.iterdir():
        if f.is_file() and f.name not in SALES_SIDE:
            shutil.copy2(f, out / f.name)          # keeps the file time, so the newest dump still wins
    return target


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--src", required=True, help="folder of day folders in the old layout (read only)")
    ap.add_argument("--dst", required=True, help="where the day folders in the client's layout go")
    ap.add_argument("--masters", default=str(ROOT / "data"), help="folder with QC_City_State_Master.csv")
    ap.add_argument("--full-days", type=int, default=3, help="first N days keep every brand (default 3)")
    ap.add_argument("--all-brands", action="store_true", help="keep every brand on every day (about 110 MB a day)")
    ap.add_argument("--real-day", action="append", default=[], metavar="DATE=PATH",
                    help="use the client's own file for that day, for example 2026-10-01=data/<file>")
    ap.add_argument("--overwrite", action="store_true", help="write days that are already in --dst again")
    args = ap.parse_args(argv)

    src, dst = Path(args.src), Path(args.dst)
    if src.resolve() == dst.resolve():
        sys.exit("--dst must be another folder than --src")
    cities_path = Path(args.masters) / CITIES
    if not cities_path.exists():
        sys.exit(f"{CITIES} not found in {args.masters}")
    cities = _text(cities_path)
    real = {}
    for item in args.real_day:
        date, _, path = item.partition("=")
        if not Path(path).exists():
            sys.exit(f"--real-day file not found: {path}")
        real[date.strip()] = Path(path)

    days = sorted(p for p in src.iterdir() if p.is_dir() and len(p.name) == 10 and p.name[4] == "-")
    if not days:
        sys.exit(f"No day folders (named like 2026-10-01) in {src}")
    began, done, skipped = time.time(), 0, 0
    for i, day in enumerate(days):
        out = dst / day.name
        if (out / cf.CLIENT_SALES_FILE).exists() and not args.overwrite:
            skipped += 1
            continue
        huft_only = not args.all_brands and i >= args.full_days
        t = time.time()
        convert_day(day, out, cities, args.masters, huft_only, real.get(day.name))
        done += 1
        kind = "HUFT rows" if huft_only else "every brand"
        print(f"{day.name}: {kind}, {time.time() - t:.0f} s")
    print(f"Converted {done} days ({skipped} already there) into {dst} in {time.time() - began:.0f} s")


if __name__ == "__main__":
    main()
