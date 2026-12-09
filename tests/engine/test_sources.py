"""Where files come from: a local folder (tests, offline work) or a Google Drive folder."""
import tempfile
import unittest
from pathlib import Path

from engine.sources import DriveSource, LocalFolderSource, SourceError, SourceFile


class TestLocalFolderSource(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def names(self):
        return sorted(f.name for f in LocalFolderSource(self.dir).list_files())

    def test_local_lists_csv_and_xlsx_only(self):
        for n in ("a.csv", "b.xlsx", "c.txt", "d.pdf", "E.CSV"):
            (self.dir / n).write_text("x", encoding="utf-8")
        self.assertEqual(self.names(), ["E.CSV", "a.csv", "b.xlsx"])

    def test_local_skips_temp_and_hidden_files(self):
        for n in ("~$b.xlsx", ".hidden.csv", "ok.csv"):
            (self.dir / n).write_text("x", encoding="utf-8")
        self.assertEqual(self.names(), ["ok.csv"])

    def test_local_ignores_subfolders(self):
        (self.dir / "sub").mkdir()
        (self.dir / "sub" / "inner.csv").write_text("x", encoding="utf-8")
        (self.dir / "folder.csv").mkdir()
        self.assertEqual(self.names(), [])

    def test_local_checksum_changes_with_content(self):
        p = self.dir / "a.csv"
        p.write_text("one", encoding="utf-8")
        first = LocalFolderSource(self.dir).list_files()[0]
        p.write_text("two", encoding="utf-8")
        second = LocalFolderSource(self.dir).list_files()[0]
        self.assertEqual(first.file_id, second.file_id)
        self.assertNotEqual(first.checksum, second.checksum)
        self.assertTrue(second.supported)

    def test_local_missing_folder_raises_source_error(self):
        with self.assertRaises(SourceError):
            LocalFolderSource(self.dir / "nope").list_files()

    def test_download_copies_bytes(self):
        (self.dir / "a.csv").write_bytes(b"City,State\n")
        src = LocalFolderSource(self.dir)
        dest = self.dir / "out" / "copy.csv"
        dest.parent.mkdir()
        src.download(src.list_files()[0], dest)
        self.assertEqual(dest.read_bytes(), b"City,State\n")


class FakeRequest:
    def __init__(self, result=None, error=None):
        self.result, self.error = result, error

    def execute(self):
        if self.error:
            raise self.error
        return self.result


class FakeFiles:
    def __init__(self, pages, content=b"", error=None):
        self.pages, self.content, self.error, self.calls = pages, content, error, []

    def list(self, **kw):
        self.calls.append(kw)
        if self.error:
            return FakeRequest(error=self.error)
        return FakeRequest(self.pages[kw.get("pageToken") or "first"])

    def get_media(self, fileId):
        return FakeRequest(self.content)


class FakeService:
    def __init__(self, files):
        self._files = files

    def files(self):
        return self._files


def drive_item(i, name, mime="text/csv"):
    return {"id": f"id{i}", "name": name, "mimeType": mime, "modifiedTime": "2026-12-09T01:00:00Z",
            "md5Checksum": f"md5{i}", "size": "10"}


class TestDriveSource(unittest.TestCase):
    def test_drive_lists_through_fake_service_with_paging(self):
        pages = {"first": {"files": [drive_item(1, "a.csv")], "nextPageToken": "p2"},
                 "p2": {"files": [drive_item(2, "b.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")]}}
        files = FakeFiles(pages)
        got = DriveSource("FOLDER", service=FakeService(files)).list_files()
        self.assertEqual([(f.file_id, f.name, f.checksum, f.size) for f in got],
                         [("id1", "a.csv", "md51", 10), ("id2", "b.xlsx", "md52", 10)])
        self.assertIn("'FOLDER' in parents", files.calls[0]["q"])
        self.assertIn("trashed=false", files.calls[0]["q"])

    def test_drive_google_native_file_marked_unsupported(self):
        pages = {"first": {"files": [drive_item(1, "Sheet", "application/vnd.google-apps.spreadsheet")]}}
        got = DriveSource("F", service=FakeService(FakeFiles(pages))).list_files()[0]
        self.assertFalse(got.supported)
        self.assertIn("Upload the file as CSV or Excel", got.note)

    def test_drive_other_types_and_temp_files_skipped(self):
        pages = {"first": {"files": [drive_item(1, "notes.pdf", "application/pdf"), drive_item(2, "~$x.xlsx")]}}
        self.assertEqual(DriveSource("F", service=FakeService(FakeFiles(pages))).list_files(), [])

    def test_drive_download_writes_dest(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "a.csv"
            src = DriveSource("F", service=FakeService(FakeFiles({}, content=b"City,State\n")))
            src.download(SourceFile("id1", "a.csv", "", "md5", 10), dest)
            self.assertEqual(dest.read_bytes(), b"City,State\n")

    def test_drive_error_becomes_source_error(self):
        files = FakeFiles({}, error=RuntimeError("404 not found"))
        with self.assertRaises(SourceError) as ctx:
            DriveSource("F", service=FakeService(files)).list_files()
        self.assertIn("404", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
