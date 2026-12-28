"""Build the demo folder for Vercel: the dashboard page, its scripts, images and data files.

Unlike the single file (scripts/build_single_file.py), the data stays in separate files,
so Home keeps its fast first screen (it draws from summaries/latest/ first) and Vercel
compresses the files when it sends them. There is no dashboard service behind it, so the
Settings page says it works on the live server.

The folder contains HUFT data. Run from the project root, after the summaries are built:
    python -m scripts.build_deploy_folder [target folder, default dist/deploy]
"""
import shutil
import sys
from pathlib import Path

from scripts.build_single_file import IMAGES, SCRIPTS

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
DATA_FILES = ["sales.json", "products.json", "listing.json", "sizes.json", "supply.json", "geo.json",
              "latest/sales.json", "latest/listing.json", "latest/sizes.json"]
OFFLINE_NOTE = "The engine is not running, so Settings is read-only. Start the service to link folders."
DEMO_SETTINGS_NOTE = ("This is a demo copy with fixed data. Settings and daily loading work on the live "
                      "dashboard server.")


def build(target=None):
    target = Path(target or ROOT / "dist" / "deploy")
    missing = [p for p in DATA_FILES if not (SITE / "summaries" / p).exists()]
    if missing:
        sys.exit("Missing in site/summaries: " + ", ".join(missing) + ". Build the summaries first.")
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)

    html = (SITE / "index.html").read_text(encoding="utf-8")
    if OFFLINE_NOTE not in html:
        sys.exit("Settings' offline note changed in site/index.html; update OFFLINE_NOTE here.")
    (target / "index.html").write_text(html.replace(OFFLINE_NOTE, DEMO_SETTINGS_NOTE), encoding="utf-8")

    for name in ["styles.css", "look.css"] + SCRIPTS + list(IMAGES):
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SITE / name, dest)
    for name in DATA_FILES:
        dest = target / "summaries" / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SITE / "summaries" / name, dest)

    size = sum(p.stat().st_size for p in target.rglob("*") if p.is_file()) / 1024 / 1024
    print(f"Wrote {target} ({size:.1f} MB)")
    return target


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else None)
