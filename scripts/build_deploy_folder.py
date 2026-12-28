"""Build the page folder for Vercel: the dashboard page with every script, style and image it loads.

The folder holds no HUFT data. The page gets its sign-in and its numbers from the dashboard service
(python -m api.serve), so on its own the folder only shows the sign-in screen. To use it, the address
it is served from must send /api/ on to a running service. Run from the project root:
    python -m scripts.build_deploy_folder [target folder, default dist/deploy]
"""
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
OFFLINE_NOTE = ("Not connected to the dashboard service, so Settings cannot be shown. "
                "Start it with python -m api.serve.")
DEMO_SETTINGS_NOTE = "Not connected to the dashboard server, so Settings cannot be shown. Please try again later."


def page_files(html):
    """What index.html loads, what Trends loads when it is opened, and the images."""
    used = re.findall(r'(?:src|href)="(?!https?:|/|#|data:)([^"?]+)', html)
    trends = (SITE / "trends.js").read_text(encoding="utf-8")
    later = re.findall(r'"([\w./-]+\.js)', re.search(r"const VENDOR = \[(.*?)\];", trends, re.S).group(1))
    images = [p.relative_to(SITE).as_posix() for p in (SITE / "img").iterdir() if p.is_file()]
    return sorted(set(used + later + images + ["vendor/LICENSES.txt"]))


def build(target=None):
    target = Path(target or ROOT / "dist" / "deploy")
    html = (SITE / "index.html").read_text(encoding="utf-8")
    if OFFLINE_NOTE not in html:
        sys.exit("Settings' offline note changed in site/index.html; update OFFLINE_NOTE here.")
    files = page_files(html)
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True)
    (target / "index.html").write_text(html.replace(OFFLINE_NOTE, DEMO_SETTINGS_NOTE), encoding="utf-8")
    for name in files:
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SITE / name, dest)

    size = sum(p.stat().st_size for p in target.rglob("*") if p.is_file()) / 1024 / 1024
    print(f"Wrote {target} ({size:.1f} MB). No data in it: the page needs a running dashboard service.")
    return target


if __name__ == "__main__":
    build(sys.argv[1] if len(sys.argv) > 1 else None)
