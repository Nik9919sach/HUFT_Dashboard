"""Vercel entry point for the online copy of the HUFT dashboard (see api/online.py).

The dashboard's code sits in huft/ next to this file, so Vercel does not mistake the api/ package
for a folder of separate functions."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "huft"))

from api.online import make_app  # noqa: E402

app = make_app()
