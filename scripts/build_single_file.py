"""Build the dashboard as one self-contained HTML file in dist/.

Everything the page needs is put inside the file: styles, scripts, the summary
files and the logos. Double-clicking the file opens the full dashboard in a browser,
with no server. Only the Rubik font loads from the internet (it falls back if offline).

The file contains HUFT data, so dist/ is kept out of Git.

Run from the project root, after python -m pipeline.build:
    python -m scripts.build_single_file
"""
import base64
import json
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
DIST = ROOT / "dist"
SCRIPTS = ["metrics.js", "look.js", "calendar.js", "category-icons.js", "app.js", "trends-core.js", "trends-calc.js", "trends.js",
           "nav.js", "settings.js"]
IMAGES = {"img/huft.svg": "image/svg+xml", "img/blinkit.png": "image/png",
          "img/zepto.png": "image/png", "img/instamart.png": "image/png"}


def data_uri(rel, mime):
    return "data:" + mime + ";base64," + base64.b64encode((SITE / rel).read_bytes()).decode()


def safe_inline(text):
    # A literal "</script" inside an inline script would end it early.
    return text.replace("</script", "<\\/script")


def build(out_name=None):
    html = (SITE / "index.html").read_text(encoding="utf-8")

    css = (SITE / "styles.css").read_text(encoding="utf-8")
    html = re.sub(r'<link rel="stylesheet" href="styles\.css[^"]*">', lambda m: "<style>\n" + css + "\n</style>", html)
    look = (SITE / "look.css").read_text(encoding="utf-8")
    html = re.sub(r'<link rel="stylesheet" href="look\.css[^"]*">', lambda m: "<style>\n" + look + "\n</style>", html)

    data = {name: json.loads((SITE / "summaries" / (name + ".json")).read_text(encoding="utf-8"))
            for name in ["sales", "products", "listing", "sizes", "supply", "geo"]}
    blocks = ["<script>window.HUFT_DATA = " + safe_inline(json.dumps(data, separators=(",", ":"))) + ";</script>"]
    for name in SCRIPTS:
        blocks.append("<script>\n" + safe_inline((SITE / name).read_text(encoding="utf-8")) + "\n</script>")
    html = re.sub(r"<!-- \?v= .*?-->\s*", "", html)
    html = re.sub(r'(\s*<script src="(?:' + "|".join(re.escape(s) for s in SCRIPTS) + r')[^"]*"></script>)+',
                  lambda m: "\n  " + "\n  ".join(blocks), html, count=1)

    for rel, mime in IMAGES.items():
        html = html.replace(rel, data_uri(rel, mime))

    # Local file references left in the page (paths built in JavaScript, src="' + ..., are fine).
    leftovers = re.findall(r'src="(?!data:|https:|\')[^"]+"|href="(?!data:|https:|#)[^"]+"', html)
    if leftovers:
        raise SystemExit("Unresolved local references: " + ", ".join(sorted(set(leftovers))))

    DIST.mkdir(exist_ok=True)
    out = DIST / (out_name or "HUFT_Dashboard_" + date.today().strftime("%d%b%Y") + ".html")
    out.write_text(html, encoding="utf-8")
    print(f"Wrote {out.relative_to(ROOT)} ({out.stat().st_size / 1024:.0f} KB)")
    return out


if __name__ == "__main__":
    build()
