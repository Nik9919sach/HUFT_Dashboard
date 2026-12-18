"""One command for every Trends check, with a pass or fail table by page element.

    python scripts/check_trends.py            # everything
    python scripts/check_trends.py --no-browser   # skip the Playwright checks

Runs: the calc checks in Node (site/trends-calc-tests.js), the static page checks, the API checks
for Trends and Home's 1 Oct numbers, then the browser checks in tests/ui (needs site/summaries/ and
`python -m playwright install chromium` once). Screenshots land in tests/ui/screens/."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "tests" / "ui" / "screens" / "results.json"


def run(args):
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args], cwd=ROOT,
                       capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def tail(out, n=1):
    lines = [x for x in out.strip().splitlines() if x.strip()]
    return " | ".join(lines[-n:]) if lines else ""


def main():
    rows = []
    groups = [
        ("calc (Node)", ["tests/test_trends_calc.py"]),
        ("static page", ["tests/test_trends_page_static.py"]),
        ("API and 1 Oct numbers", ["tests/test_check_numbers.py", "tests/api"]),
    ]
    for name, args in groups:
        code, out = run(args)
        rows.append((name, "PASS" if code == 0 else ("SKIP" if "skipped" in out and "passed" not in out else "FAIL"), tail(out)))
    if "--no-browser" not in sys.argv:
        if RESULTS.exists():
            RESULTS.unlink()
        code, out = run(["tests/ui", "-rs"])
        if RESULTS.exists():
            for r in json.loads(RESULTS.read_text(encoding="utf-8")):
                rows.append((r["el"], {"passed": "PASS", "failed": "FAIL", "skipped": "SKIP"}[r["outcome"]],
                             r["check"] + (": " + r["why"] if r["why"] else "")))
        else:
            rows.append(("browser checks", "FAIL" if code else "SKIP", tail(out, 3)))
    w = max(len(r[0]) for r in rows)
    print("\n" + "Element".ljust(w) + "  Result  Check")
    print("-" * (w + 60))
    for el, res, why in rows:
        print(el.ljust(w) + "  " + res.ljust(6) + "  " + why[:150])
    bad = sum(1 for r in rows if r[1] == "FAIL")
    print("-" * (w + 60))
    print(f"{len(rows) - bad} of {len(rows)} rows did not fail." + (f" {bad} failed." if bad else ""))
    timing = ROOT / "tests" / "ui" / "screens" / "timings.json"
    if timing.exists():
        print("30-day redraw times (ms):", json.loads(timing.read_text())["redraw_30d_ms"])
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
