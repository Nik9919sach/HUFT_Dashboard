"""All setup in one file: config.toml next to this project (copy config.example.toml).
Relative paths are read from the folder that holds the config file."""
import tomllib
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path


@dataclass(frozen=True)
class Config:
    admin_password_hash: str
    secret_key: str
    run_time: time
    data_dir: Path
    out_dir: Path
    db_path: Path
    credentials_file: Path
    host: str
    port: int
    dashboard_db: Path | None = None    # [api] data_db: the database the dashboard reads; Run now fills it


def load(path) -> Config:
    path = Path(path).resolve()
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    base = path.parent
    admin, engine, drive, server, api = (raw.get(k, {}) for k in ("admin", "engine", "drive", "server", "api"))

    def where(value):
        p = Path(value)
        return p if p.is_absolute() else base / p

    return Config(
        admin_password_hash=admin.get("password_hash", ""),
        secret_key=admin.get("secret_key", ""),
        run_time=datetime.strptime(engine.get("run_time", "07:00"), "%H:%M").time(),
        data_dir=where(engine.get("data_dir", "data")),
        out_dir=where(engine.get("out_dir", "site/summaries")),
        db_path=where(engine.get("db_path", "engine/state.db")),
        credentials_file=where(drive.get("credentials_file", "secrets/google-credentials.json")),
        host=server.get("host", "127.0.0.1"),
        port=int(server.get("port", 8050)),
        dashboard_db=where(api["data_db"]) if api.get("data_db") else None,
    )
