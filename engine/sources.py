"""Where report files come from.

LocalFolderSource reads a folder on this machine (used by the tests and for working offline).
DriveSource reads one Google Drive folder through the Drive API, signed in as a service account
(or a saved user sign-in) that the folder is shared with.

Only CSV and Excel (.xlsx) files are picked up, in the folder and in every folder inside it (for
example one folder per day). A file inside a subfolder is named with its path, such as
"2026-10-02/Zepto.csv". Excel lock files (~$name.xlsx) and hidden files and folders are ignored. Google Docs and Sheets files are listed as not supported, so the admin
sees why they were not loaded.
"""
import hashlib
import json
import os
import shutil
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

SUPPORTED_SUFFIXES = (".csv", ".xlsx")
MAX_DEPTH = 8   # folders inside folders; a guard against loops
GOOGLE_NATIVE = "application/vnd.google-apps"
GOOGLE_FOLDER = "application/vnd.google-apps.folder"
NATIVE_NOTE = "Google Docs and Sheets files are not supported. Upload the file as CSV or Excel."
DRIVE_SCOPES = ["https://www.googleapis.com/auth/drive.readonly"]


class SourceError(Exception):
    """The folder could not be read (missing, not shared, no network)."""


@dataclass(frozen=True)
class SourceFile:
    file_id: str
    name: str
    modified: str
    checksum: str
    size: int
    supported: bool = True
    note: str = ""


class Source(Protocol):
    def list_files(self) -> list[SourceFile]: ...

    def download(self, file: SourceFile, dest: Path) -> None: ...


# A run lists a folder in two steps so it can show progress and skip work:
#   scan()                   every file with its name, size and time, read from the folder listing only
#   with_checksum(f, known)  the same file with its checksum. A local file whose size and time match what
#                            the ledger saw last time keeps that checksum without being read again.
# Sources without these two (test fakes, older code) are read with list_files() instead.


@dataclass(frozen=True)
class Known:
    """What the ledger saw last time for one file."""
    checksum: str
    size: int | None
    modified: str | None


def _sha256(path, chunk=1 << 20):
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


def _skipped_name(name):
    return name.startswith("~$") or name.startswith(".")


def _wanted(name):
    return not _skipped_name(name) and name.lower().endswith(SUPPORTED_SUFFIXES)


class LocalFolderSource:
    def __init__(self, path):
        self.path = Path(path)

    def scan(self):
        """Every wanted file, from the folder listing only: no file is opened."""
        if not self.path.is_dir():
            raise SourceError(f"Folder not found: {self.path}")
        out = []
        for folder, dirs, names in os.walk(self.path):
            dirs[:] = sorted(d for d in dirs if not _skipped_name(d))
            for name in sorted(names):
                if not _wanted(name):
                    continue
                p = Path(folder) / name
                rel = p.relative_to(self.path).as_posix()
                stat = p.stat()
                modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
                out.append(SourceFile(rel, rel, modified, "", stat.st_size))
        return out

    def with_checksum(self, file, known=None):
        """The file with its checksum. Same size and time as last time: the old checksum, no read."""
        if file.checksum:
            return file
        if known and known.checksum and known.size == file.size and known.modified == file.modified:
            return replace(file, checksum=known.checksum)
        return replace(file, checksum=_sha256(self.path / file.file_id))

    def list_files(self):
        return [self.with_checksum(f) for f in self.scan()]

    def download(self, file, dest):
        shutil.copyfile(self.path / file.file_id, dest)


def _drive_service(credentials_file):
    from google.oauth2 import credentials as user_creds, service_account
    from googleapiclient.discovery import build

    info = json.loads(Path(credentials_file).read_text(encoding="utf-8"))
    if info.get("type") == "service_account":
        creds = service_account.Credentials.from_service_account_info(info, scopes=DRIVE_SCOPES)
    else:
        creds = user_creds.Credentials.from_authorized_user_info(info, scopes=DRIVE_SCOPES)
    return build("drive", "v3", credentials=creds, cache_discovery=False)


class DriveSource:
    def __init__(self, folder_id, credentials_file=None, service=None):
        self.folder_id = folder_id
        self._credentials_file = credentials_file
        self._service = service

    def _svc(self):
        if self._service is None:
            if not self._credentials_file or not Path(self._credentials_file).exists():
                raise SourceError("Google Drive sign-in file not found. Check drive.credentials_file in config.toml.")
            try:
                self._service = _drive_service(self._credentials_file)
            except Exception as exc:  # bad key file, no network
                raise SourceError(f"Could not sign in to Google Drive: {exc}") from exc
        return self._service

    def scan(self):
        return self.list_files()     # Drive gives each file's checksum in the listing

    def with_checksum(self, file, known=None):
        return file

    def list_files(self):
        out, seen = [], set()
        try:
            self._walk(self.folder_id, "", 0, seen, out)
        except SourceError:
            raise
        except Exception as exc:
            raise SourceError(f"Could not read the Drive folder: {exc}") from exc
        return sorted(out, key=lambda f: (f.modified, f.name))

    def _walk(self, folder_id, prefix, depth, seen, out):
        if folder_id in seen or depth > MAX_DEPTH:   # a folder that contains itself is read once
            return
        seen.add(folder_id)
        query = f"'{folder_id}' in parents and trashed=false"
        token, subfolders = None, []
        while True:
            page = self._svc().files().list(
                q=query, pageSize=1000, pageToken=token, orderBy="modifiedTime",
                fields="nextPageToken, files(id, name, mimeType, modifiedTime, md5Checksum, size)",
                supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
            for item in page.get("files", []):
                name, mime = item["name"], item.get("mimeType", "")
                if _skipped_name(name):
                    continue
                shown = prefix + name
                if mime == GOOGLE_FOLDER:
                    subfolders.append((item["id"], shown + "/"))
                elif mime.startswith(GOOGLE_NATIVE):
                    out.append(SourceFile(item["id"], shown, item.get("modifiedTime", ""),
                                          item.get("modifiedTime", ""), 0, False, NATIVE_NOTE))
                elif _wanted(name):
                    out.append(SourceFile(item["id"], shown, item.get("modifiedTime", ""),
                                          item.get("md5Checksum", ""), int(item.get("size", 0))))
            token = page.get("nextPageToken")
            if not token:
                break
        for sub_id, sub_prefix in subfolders:
            self._walk(sub_id, sub_prefix, depth + 1, seen, out)

    def download(self, file, dest):
        data = self._svc().files().get_media(fileId=file.file_id).execute()
        Path(dest).write_bytes(data)
