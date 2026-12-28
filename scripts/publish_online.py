"""Publish the sales data to the online dashboard. Run it after Run now has loaded new files.

    python scripts/publish_online.py [config.toml]             make the small copy, check it, send it to Vercel
    python scripts/publish_online.py [config.toml] --local     the same, but only into dist/online-store

Asks for the private store's key, or reads it from BLOB_READ_WRITE_TOKEN. If it is set, also uses
VERCEL_DEPLOY_HOOK (an address that makes Vercel build again, so the new days show). Each publish goes to
its own folder and data/latest.json is switched last, so a build never sees half of one. The two newest are kept."""
import getpass
import gzip
import json
import os
import shutil
import sqlite3
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts import build_online_data      # noqa: E402

KEEP = 2


def pack(huft_db, state_db, out, say=print):
    """Everything one publish holds, in the folder out: huft.db.gz, state.db.gz, held/*.npz."""
    out = Path(out)
    shutil.rmtree(out, ignore_errors=True)
    small = build_online_data.build(huft_db, out, say)
    old, new = sqlite3.connect(f"file:{Path(state_db).as_posix()}?mode=ro", uri=True), sqlite3.connect(out / "state.db")
    old.backup(new)
    old.close()
    new.close()
    for path in (small, out / "state.db"):
        with open(path, "rb") as src, gzip.open(str(path) + ".gz", "wb", 9) as dst:
            shutil.copyfileobj(src, dst, 4 << 20)
        path.unlink()
    return {p.relative_to(out).as_posix(): p.stat().st_size for p in sorted(out.rglob("*")) if p.is_file()}


def latest(files, now):
    return {"folder": now.strftime("%Y-%m-%d-%H%M%S"), "files": files,
            "info": {"published": f"{now.day} {now:%b %Y}, {int(now.strftime('%I'))}:{now:%M} {now:%p}".replace("AM", "am").replace("PM", "pm")}}


def send(out, note, token):
    from vercel.blob import sync as blob
    os.environ["BLOB_READ_WRITE_TOKEN"] = token
    for name in note["files"]:
        path = Path(out) / name
        with open(path, "rb") as f:
            blob.put_blob(f"data/{note['folder']}/{name}", f, access="private", content_length=path.stat().st_size)
        print("  sent", name)
    blob.put_blob("data/latest.json", json.dumps(note).encode(), access="private", allow_overwrite=True, cache_control_max_age=60)
    stored = [b.pathname for b in blob.query_blobs(prefix="data/")]
    folders = sorted({p.split("/")[1] for p in stored if p.count("/") > 1})
    old = [p for p in stored if p.count("/") > 1 and p.split("/")[1] in folders[:-KEEP]]
    if old:
        blob.delete_blob(old)


def main(argv):
    from api.config import load
    from engine.config import load as load_engine
    args = [a for a in argv if a != "--local"]
    config = args[0] if args else str(ROOT / "config.toml")
    token = None
    if "--local" not in argv:
        try:
            import vercel.blob       # noqa: F401
        except ImportError:
            sys.exit("Install the Vercel package first:  python -m pip install vercel")
        token = (os.environ.get("BLOB_READ_WRITE_TOKEN")
                 or getpass.getpass("Paste BLOB_READ_WRITE_TOKEN from Vercel (it stays hidden), then Enter: ")).strip().strip('"')
        if not token.startswith("vercel_blob_rw_"):
            sys.exit("That is not a Blob token. It starts with vercel_blob_rw_")
    out = ROOT / "dist" / "online-pack"
    note = latest(pack(load(config).data_db, load_engine(config).db_path, out), datetime.now())
    print(f"{sum(note['files'].values()) / 1e6:.0f} MB to send")
    if "--local" in argv:
        store = ROOT / "dist" / "online-store" / "data"
        shutil.rmtree(store, ignore_errors=True)
        shutil.copytree(out, store / note["folder"])
        (store / "latest.json").write_text(json.dumps(note), encoding="utf-8")
        print("Ready in", store.parent)
        return
    send(out, note, token)
    hook = os.environ.get("VERCEL_DEPLOY_HOOK")
    if hook:
        time.sleep(65)      # storage may hand out the old latest.json for up to a minute
        urllib.request.urlopen(urllib.request.Request(hook, method="POST"), timeout=30).close()
        print("Published. Vercel is building; the new days show in a few minutes.")
    else:
        print("Sent. Press Redeploy in Vercel to show the new days.")


if __name__ == "__main__":
    main(sys.argv[1:])
