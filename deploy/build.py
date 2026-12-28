"""Vercel's build step: the page to public/, the code to app/, and the sales copy from private storage.

The sales copy is put in storage by scripts/publish_online.py. It is never in Git. To try the build on
this computer:  set HUFT_ONLINE_DATA to a folder made by publish_online.py --local, then
python deploy/build.py"""
import gzip
import json
import os
import shutil
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))


def private_store():
    token = os.environ.get("BLOB_READ_WRITE_TOKEN", "")
    parts = token.split("_")
    if len(parts) < 5:
        sys.exit("BLOB_READ_WRITE_TOKEN is not set. Connect the private Blob store to this Vercel project.")
    base = f"https://{parts[3].lower()}.private.blob.vercel-storage.com/"

    def fetch(path, dest=None):
        req = urllib.request.Request(base + path, headers={"Authorization": "Bearer " + token, "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=120) as r:
            if dest is None:
                return r.read()
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, "wb") as out:
                shutil.copyfileobj(r, out, 1 << 20)
    return fetch


def local_folder(folder):
    def fetch(path, dest=None):
        if dest is None:
            return (Path(folder) / path).read_bytes()
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(Path(folder) / path, dest)
    return fetch


def main():
    from scripts import build_deploy_folder
    build_deploy_folder.build(HERE / "public")
    app = HERE / "app"
    shutil.rmtree(app, ignore_errors=True)
    skip = shutil.ignore_patterns("__pycache__", "generator", "*.db")
    for name in ("api", "engine", "pipeline"):
        shutil.copytree(ROOT / name, app / name, ignore=skip)

    fetch = local_folder(os.environ["HUFT_ONLINE_DATA"]) if os.environ.get("HUFT_ONLINE_DATA") else private_store()
    latest = json.loads(fetch("data/latest.json"))
    for name, size in latest["files"].items():
        dest = app / "data" / name
        fetch(f"data/{latest['folder']}/{name}", dest)
        if dest.stat().st_size != size:
            sys.exit(f"{name} did not arrive whole")
    # Only a little space to unpack in at start: half the data stays in the package, ready to read.
    from scripts.split_online_data import split
    packed, plain = app / "data" / "huft.db.gz", HERE / "huft.db"
    with gzip.open(packed, "rb") as src, open(plain, "wb") as out:
        shutil.copyfileobj(src, out, 4 << 20)
    split(plain, app / "data" / "listed.db")
    with open(plain, "rb") as src, gzip.open(packed, "wb", 6) as out:
        shutil.copyfileobj(src, out, 4 << 20)
    print(f"To unpack at start: {plain.stat().st_size / 1e6:.0f} MB")
    plain.unlink()
    size = sum(p.stat().st_size for p in app.rglob("*") if p.is_file()) / 1e6
    print(f"Code and data in the package: {size:.0f} MB")
    info = latest["info"] | {"code": (os.environ.get("VERCEL_GIT_COMMIT_SHA") or "")[:7] or None}
    (app / "data" / "info.json").write_text(json.dumps(info), encoding="utf-8")
    print(f"Sales copy {latest['folder']}: {len(latest['files'])} files, {sum(latest['files'].values()) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
