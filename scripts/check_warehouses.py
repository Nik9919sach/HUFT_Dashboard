"""List warehouses in the client's supply files that are not in HUFT_Warehouse_City_Map.

    python -m scripts.check_warehouses --data-dir D:/HUFT_data

--data-dir is the engine's data folder (or any folder with the supply files and the map). For each
warehouse the map does not know, it prints the platform, the name, the city the dashboard uses now
(a guess from the name, or Not mapped) and the files it is in. Add those rows to the "Warehouse map"
sheet of the map, then press Run now. Exit code 1 when any warehouse is missing, 0 when none is.
The same list shows in Settings, Files tab, after every rebuild.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pipeline.warehouse_check import unmapped_warehouses  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data-dir", default=str(ROOT / "data"), help="folder with the supply files and the map")
    args = ap.parse_args(argv)
    rows = unmapped_warehouses(args.data_dir)
    if rows.empty:
        print("Every warehouse in the supply files is in the city map.")
        return 0
    print(f"{len(rows)} warehouses are not in the city map:")
    for r in rows.itertuples():
        city = f"{r.city_used} (a guess, not from the map)" if r.guessed else "no city (shows as Not mapped)"
        print(f"  {r.platform:<9} {r.warehouse:<34} dashboard uses {city}; in {', '.join(r.files)}")
    print("Add them to the Warehouse map sheet of HUFT_Warehouse_City_Map, then press Run now.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
