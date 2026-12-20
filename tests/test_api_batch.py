"""The page's batching of widget calls (site/api.js), run in Node with a pretend server, no browser."""
import shutil
import subprocess
from pathlib import Path

import pytest

RUNNER = Path(__file__).parent / "js" / "run-api-batch-tests.js"


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js")
def test_api_batching():
    r = subprocess.run(["node", str(RUNNER)], capture_output=True, text=True, timeout=60)
    fails = [line for line in r.stdout.splitlines() if line.startswith("FAIL")]
    assert r.returncode == 0 and not fails, "\n".join(fails) or r.stderr
