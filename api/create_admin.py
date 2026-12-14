"""Create the first admin: python -m api.create_admin USERNAME [config.toml]. Asks for the password."""
import getpass
import sys
import time

from . import db
from .auth import store
from .config import load

if __name__ == "__main__":
    cfg = load(sys.argv[2] if len(sys.argv) > 2 else "config.toml")
    pw = getpass.getpass("Password (10+ characters): ")
    if len(pw) < cfg.min_password:
        sys.exit("Too short.")
    conn = db.open_auth(cfg.auth_db)
    store.create_user(conn, sys.argv[1], pw, role="admin", now=time.time())
    print("Admin created.")
