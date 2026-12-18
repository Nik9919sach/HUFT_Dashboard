"""The Trends page's own small sums (site/trends-calc.js), run in Node so they need no browser.
The same checks run in site/trends-tests.html in any browser."""
import shutil
import subprocess
from pathlib import Path

import pytest

RUNNER = Path(__file__).parent / "js" / "run-trends-calc-tests.js"


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_trends_calc():
    r = subprocess.run(["node", str(RUNNER)], capture_output=True, text=True, timeout=60)
    fails = [line for line in r.stdout.splitlines() if line.startswith("FAIL")]
    assert r.returncode == 0 and not fails, "\n".join(fails) or r.stderr
