"""Run the dashboard: python -m api.serve [config.toml]  (waitress, 16 threads, up to 1,000 open connections).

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
    try:   # read the day totals into memory now, so the first person does not wait for it
        from . import db as dbmod, metrics
        conn = dbmod.open_data_ro(cfg.data_db)
        metrics.warm(conn)
        conn.close()
    except Exception as exc:   # no data yet: the first call reads it, or says the data is not available
        print(f"Could not read the data ahead: {exc}")
    # Each browser keeps up to six connections open, so waitress's default of 100 is full at about
    # 17 people. 1,000 leaves room for the 150 users the dashboard is built for.
    serve(create_app(cfg), host=host, port=port, threads=16, connection_limit=1000)
