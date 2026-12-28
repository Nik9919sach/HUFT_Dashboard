"""The engine's settings, from the same config.toml as the dashboard ([engine], [drive], [api]).
Relative paths are read from the folder that holds the config file.

Sign-in is the dashboard's own ([api] and api/auth): there is no separate admin password."""
import tomllib
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path


@dataclass(frozen=True)
class Config:
    run_time: time
    data_dir: Path
    out_dir: Path
    db_path: Path
    credentials_file: Path
    dashboard_db: Path | None = None    # [api] data_db: the database the dashboard reads; every run fills it
    code: str | None = None             # the code version, where there is no git checkout to ask (online)


def load(path) -> Config:
    path = Path(path).resolve()
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    base = path.parent
    engine, drive, api = (raw.get(k, {}) for k in ("engine", "drive", "api"))

    def where(value):
        p = Path(value)
        return p if p.is_absolute() else base / p

    return Config(
        run_time=datetime.strptime(engine.get("run_time", "07:00"), "%H:%M").time(),
        data_dir=where(engine.get("data_dir", "data")),
        out_dir=where(engine.get("out_dir", "site/summaries")),
        db_path=where(engine.get("db_path", "engine/state.db")),
        credentials_file=where(drive.get("credentials_file", "secrets/google-credentials.json")),
        dashboard_db=where(api["data_db"]) if api.get("data_db") else None,
    )
