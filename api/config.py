"""Settings for the API. Real values come from config.toml (kept out of Git)."""
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .pg import is_pg


@dataclass
class Config:
    data_db: str                      # huft.db: sales data, opened read-only by the API
    auth_db: str                      # auth.db: users, sessions, audit log
    secret_key: bytes                 # Fernet key that seals the session token
    secure_cookie: bool = True        # False only for plain-HTTP testing on localhost
    idle_seconds: int = 30 * 60       # session ends after 30 min without use
    absolute_seconds: int = 12 * 3600  # and after 12 h in total
    rate_per_min: int = 300           # calls per signed-in user per minute
    login_per_min: int = 60           # login calls per source address per minute
    max_failures: int = 5             # wrong passwords before lockout
    failure_window: int = 15 * 60     # ...within this many seconds; lockout lasts as long
    min_password: int = 10
    host: str = "127.0.0.1"           # 127.0.0.1 = this computer only
    port: int = 8060
    site_dir: str | None = None       # the page's folder (site/), served from the same address as the API
    clock: Callable[[], float] = field(default=time.time)
    rca_db: str | None = None         # rca.db: saved RCA cases. Not set = next to auth.db

    held_dir: str | None = None       # ready made tables (scripts/build_online_data.py). Not set = held/ next to data_db
    listed_db: str | None = None      # fact_listed in a file of its own (scripts/split_online_data.py). Not set = in data_db
    view_only: str | None = None      # online: when this copy was published. Settings then only shows, never runs

    def __post_init__(self):
        if self.rca_db is None:
            self.rca_db = self.auth_db if is_pg(self.auth_db) else str(Path(self.auth_db).with_name("rca.db"))


def load(path: str) -> Config:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    # config.toml also holds the engine's own sections; the API reads its [api] section.
    raw = dict(raw["api"]) if "api" in raw else raw
    raw["secret_key"] = raw["secret_key"].encode()
    return Config(**raw)
