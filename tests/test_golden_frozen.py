"""Guard: the frozen check numbers must not change.

The hash is taken over the parsed JSON (keys sorted, no spaces), so line endings
or indentation changes do not trip it, but any changed number does.
If Nikhil approves new check numbers, he updates the file and this hash together.
"""
import hashlib
import json
import unittest

from tests import real_data as rd

FROZEN_SHA256 = "7de5dcfcfed7e7882a6f3768ec35c2a0cb015fc51b783bd602ce0025a7851efe"


class TestGoldenFrozen(unittest.TestCase):
    def test_check_numbers_file_is_unchanged(self):
        with open(rd.GOLDEN_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
        canonical = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(
            hashlib.sha256(canonical).hexdigest(),
            FROZEN_SHA256,
            "tests/golden/check_numbers_1oct2026.json changed. Only Nikhil may change it.",
        )


if __name__ == "__main__":
    unittest.main()
