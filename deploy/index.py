"""The dashboard service on Vercel. deploy/build.py puts the code and the sales copy next to this file.

At start the sales copy is unpacked to the machine's temporary folder (it is only ever read). Accounts and
RCA cases are in Postgres (DATABASE_URL), because nothing written here is kept."""
import hmac
import json
import os
import shutil
import sys
import tempfile
import time
from compression import zstd
from datetime import time as clock_time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "app"))
DATA = HERE / "app" / "data"
WORK = Path(tempfile.gettempdir()) / "huft"


def _unpack():
    """Written under another name first, so a start that was cut short never leaves half a database."""
    WORK.mkdir(parents=True, exist_ok=True)
    for name in ("huft.db", "state.db"):
        dest, part = WORK / name, WORK / (name + ".part")
        if not dest.exists():
            with zstd.open(DATA / (name + ".zst"), "rb") as src, open(part, "wb") as out:
                shutil.copyfileobj(src, out, 4 << 20)
            part.replace(dest)


def _need(name):
    value = os.environ.get(name)
    if not value:
        raise RuntimeError(f"{name} is not set in the Vercel project's environment variables")
    return value


def _make():
    from flask import request
    from werkzeug.middleware.proxy_fix import ProxyFix

    from api import db as dbmod
    from api.app import create_app
    from api.auth.guard import guard
    from api.config import Config
    from api.envelope import ApiError
    from api.rca import detect
    from engine.config import Config as EngineConfig

    started = time.perf_counter()
    _unpack()
    # The biggest table stays in memory: the temporary folder also has to hold the Python packages.
    listed, keep = dbmod.hold_in_memory(zstd.decompress((DATA / "listed.db.zst").read_bytes()), "listed")
    # Vercel gives every file the same old date, so a browser could take a changed page for the one it has.
    # A fresh copy has today's date.
    shutil.copytree(HERE / "app" / "site", WORK / "site", copy_function=shutil.copyfile, dirs_exist_ok=True)
    info = json.loads((DATA / "info.json").read_text(encoding="utf-8"))
    cfg = Config(data_db=str(WORK / "huft.db"), auth_db=_need("DATABASE_URL"), secret_key=_need("HUFT_SECRET_KEY").encode(),
                 secure_cookie=True, held_dir=str(DATA / "held"), listed_db=listed, view_only=info["published"],
                 site_dir=str(WORK / "site"))
    engine = EngineConfig(run_time=clock_time(7), data_dir=WORK, out_dir=DATA, db_path=WORK / "state.db",
                          credentials_file=WORK / "none.json", dashboard_db=WORK / "huft.db", code=info.get("code"))
    app = create_app(cfg, engine)
    app.config["KEEP"] = keep
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)       # the visitor's address, for the sign-in lockout

    @app.get("/api/v1/daily")
    @guard("public")
    def daily():
        """Called once a day by Vercel (vercel.json). Keeps the free database awake, and runs the weekly RCA
        check, which does nothing while automatic alerts are off."""
        secret = os.environ.get("CRON_SECRET", "")
        if not secret or not hmac.compare_digest(request.headers.get("Authorization", ""), "Bearer " + secret):
            raise ApiError(403, "FORBIDDEN", "Not allowed.")
        detect.after_run(cfg.data_db, cfg.rca_db, cfg.clock())
        return {"done": True}

    print(f"Ready in {time.perf_counter() - started:.1f} s")
    return app


app = _make()
