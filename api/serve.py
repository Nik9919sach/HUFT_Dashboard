"""Run the dashboard: python -m api.serve [config.toml]  (waitress, 16 threads).

Serves the page (site/) and the API (/api/v1) from one address, so the sign-in cookie works.
Settings come from the [api] section of config.toml (see config.example.toml).
"""
import sys
from pathlib import Path

from waitress import serve

from .app import create_app
from .config import load

ROOT = Path(__file__).resolve().parent.parent

if __name__ == "__main__":
    cfg = load(sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "config.toml"))
    if cfg.site_dir is None:
        cfg.site_dir = str(ROOT / "site")
    host, port = cfg.host, cfg.port
    print(f"HUFT dashboard on http://{host}:{port}/  (data: {cfg.data_db})")
    serve(create_app(cfg), host=host, port=port, threads=16)
