"""Make synthetic daily HUFT files from the real 1 Oct files.

    python scripts/generate_data.py --days 7
    python scripts/generate_data.py --days 30 --drive "G:/My Drive/HUFT_Generated_Data"

Writes one folder per day into --out (default data/generated, kept out of Git).
With --drive, the day folders are also copied to that folder (Google Drive for desktop
then uploads them). Same --seed gives the same files every time.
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
    args = ap.parse_args()

    began = time.time()
    out = generator.generate(start=args.start, days=args.days, seed=args.seed, data_dir=args.data, out_dir=args.out)
    print(f"Wrote {args.days} days to {out} in {time.time() - began:.0f} s")

    if args.drive:
        drive = Path(args.drive)
        if not drive.exists():
            sys.exit(f"Drive folder not found: {drive}")
        for day in sorted(p for p in Path(out).iterdir() if p.is_dir()):
            shutil.copytree(day, drive / day.name, dirs_exist_ok=True)
        print(f"Copied the day folders to {drive}")


if __name__ == "__main__":
    main()
