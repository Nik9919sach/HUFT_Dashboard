"""Vercel's build step: the page and the code to app/, and the sales copy from private storage.

The sales copy is put in storage by scripts/publish_online.py. It is never in Git. To try the build on
this computer:  set HUFT_ONLINE_DATA to a folder made by publish_online.py --local, then
python deploy/build.py"""
import gzip
import json
import os
import shutil
import sys
import urllib.request
from compression import zstd
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
LEVEL = 15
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
    app = HERE / "app"
    shutil.rmtree(app, ignore_errors=True)
    # The service sends the page itself, as on the laptop: Vercel only serves files that were there before the build.
    build_deploy_folder.build(app / "site")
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
    # Vercel allows about 225 MB for code and data together, so pack tighter than the upload did. The
    # biggest table goes in a file of its own, which index.py keeps in memory.
    from scripts.split_online_data import split
    data, plain = app / "data", HERE / "work"
    shutil.rmtree(plain, ignore_errors=True)
    plain.mkdir()
    for name in ("huft.db", "state.db"):
        with gzip.open(data / (name + ".gz"), "rb") as src, open(plain / name, "wb") as out:
            shutil.copyfileobj(src, out, 4 << 20)
        (data / (name + ".gz")).unlink()
    split(plain / "huft.db", plain / "listed.db")
    level = {zstd.CompressionParameter.compression_level: LEVEL, zstd.CompressionParameter.nb_workers: os.cpu_count() or 1}
    for path in sorted(plain.iterdir()):
        with open(path, "rb") as src, zstd.open(data / (path.name + ".zst"), "wb", options=level) as out:
            shutil.copyfileobj(src, out, 4 << 20)
        print(f"  {path.name}: {path.stat().st_size / 1e6:.0f} MB, packed {(data / (path.name + '.zst')).stat().st_size / 1e6:.0f} MB")
    shutil.rmtree(plain)
    size = sum(p.stat().st_size for p in app.rglob("*") if p.is_file()) / 1e6
    print(f"Code and data in the package: {size:.0f} MB of about 200 MB")
    if size > 200:
        sys.exit("Too big for Vercel. Publish fewer months.")
    info = latest["info"] | {"code": (os.environ.get("VERCEL_GIT_COMMIT_SHA") or "")[:7] or None}
    (app / "data" / "info.json").write_text(json.dumps(info), encoding="utf-8")
    print(f"Sales copy {latest['folder']}: {len(latest['files'])} files, {sum(latest['files'].values()) / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
