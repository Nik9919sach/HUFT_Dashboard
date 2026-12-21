"""Run the HUFT dashboard: python -m api.serve [config.toml]

One service, one address, one sign-in:
  - the pages (site/) and the dashboard API (/api/v1),
  - Settings: linked Drive folders and Run now (/api/v1/settings, admin accounts only),
  - the daily run at [engine] run_time, which copies new files, rebuilds the numbers and fills the
    dashboard's database. The open dashboard shows the new days on its next click,
  - at start, any days the dashboard's database is missing are filled in the background.

Waitress, 16 threads, up to 1,000 open connections. Settings come from config.toml
(see config.example.toml). python -m server.app starts the same service.
"""
import argparse
import sys
from pathlib import Path

from waitress import serve

from engine import config as engine_config_module

from .app import create_app
from .config import load

ROOT = Path(__file__).resolve().parent.parent


def build(config_path, schedule=True, catch_up=True):
    """The whole service from one config.toml: the dashboard app with its engine attached."""
    cfg = load(str(config_path))
    if cfg.site_dir is None:
        cfg.site_dir = str(ROOT / "site")
    raw = Path(config_path).read_text(encoding="utf-8")
    engine_cfg = engine_config_module.load(config_path) if "[engine]" in raw else None
    app = create_app(cfg, engine_cfg, schedule=schedule and engine_cfg is not None,
                     catch_up=catch_up and engine_cfg is not None)
    return cfg, engine_cfg, app


def main(argv=None):
    ap = argparse.ArgumentParser(description="Run the HUFT dashboard (pages, API, Settings and the daily run).")
    ap.add_argument("config", nargs="?", default=str(ROOT / "config.toml"),
                    help="settings file (default: config.toml in the project folder)")
    ap.add_argument("--config", dest="config_opt", help=argparse.SUPPRESS)   # the old server.app form
    args = ap.parse_args(argv)
    path = Path(args.config_opt or args.config)
    if not path.exists():
        sys.exit(f"{path} not found. Copy config.example.toml to config.toml and fill it in.")
    cfg, engine_cfg, app = build(path)
    print(f"HUFT dashboard on http://{cfg.host}:{cfg.port}/  (data: {cfg.data_db})")
    engine = app.extensions.get("huft_engine")
    if engine is None:
        print("No [engine] section in the config: Settings, Run now and the daily run are off.")
    else:
        print(f"Daily run at {engine_cfg.run_time.strftime('%H:%M')}: new files in the linked folders "
              f"reach the dashboard by themselves. Code version {engine.code or 'unknown'}.")
    try:   # read the day totals into memory now, so the first person does not wait for it
        from . import db as dbmod, metrics
        conn = dbmod.open_data_ro(cfg.data_db)
        metrics.warm(conn)
        conn.close()
    except Exception as exc:   # no data yet: the first call reads it, or says the data is not available
        print(f"Could not read the data ahead: {exc}")
    # Each browser keeps up to six connections open, so waitress's default of 100 is full at about
    # 17 people. 1,000 leaves room for the 150 users the dashboard is built for.
    serve(app, host=cfg.host, port=cfg.port, threads=16, connection_limit=1000)


if __name__ == "__main__":
    main()
