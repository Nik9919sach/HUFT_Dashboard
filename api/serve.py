"""Run the API: python -m api.serve [config.toml]  (waitress, 16 threads)."""
import sys

from waitress import serve

from .app import create_app
from .config import load

if __name__ == "__main__":
    cfg = load(sys.argv[1] if len(sys.argv) > 1 else "config.toml")
    serve(create_app(cfg), host="127.0.0.1", port=8050, threads=16)
