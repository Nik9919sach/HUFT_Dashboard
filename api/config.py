"""Settings for the API. Real values come from config.toml (kept out of Git)."""
import time
import tomllib
from dataclasses import dataclass, field
from typing import Callable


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
    clock: Callable[[], float] = field(default=time.time)


def load(path: str) -> Config:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    raw["secret_key"] = raw["secret_key"].encode()
    return Config(**raw)
