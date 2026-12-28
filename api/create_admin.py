"""Create an account. Asks for the password.

    python -m api.create_admin USERNAME [config.toml]             an admin
    python -m api.create_admin USERNAME [config.toml] --viewer    can open Home, Trends and RCA, not Settings

With the environment variable DATABASE_URL set, the account is made in the online database."""
import getpass
import os
import sys
import time

from . import db
from .auth import store
from .config import load

if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--viewer"]
    role = "viewer" if "--viewer" in sys.argv else "admin"
    if not args:
        sys.exit(__doc__)
    url = os.environ.get("DATABASE_URL")
    path, shortest = (url, 10) if url else (lambda c: (c.auth_db, c.min_password))(load(args[1] if len(args) > 1 else "config.toml"))
    pw = getpass.getpass("Password (10+ characters): ")
    if len(pw) < shortest:
        sys.exit("Too short.")
    conn = db.open_auth(path)
    store.create_user(conn, args[0], pw, role=role, now=time.time())
    print(f"{role.capitalize()} {args[0]} created" + (" online." if url else "."))
