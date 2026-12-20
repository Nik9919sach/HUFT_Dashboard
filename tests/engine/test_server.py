"""The web service: serves the dashboard and the settings API."""
import gzip
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime
from pathlib import Path

from werkzeug.security import generate_password_hash

from engine.config import Config, load
from server.app import create_app, drive_folder_id
from tests.test_inbox_sales import offtake_row, write_csv

PASSWORD = "correct horse"
SECRET = "test-secret-key-123"


class SlowBuild:
    def __init__(self):
        self.release = threading.Event()
        self.calls = 0

    def __call__(self, data_dir, out_dir):
        self.calls += 1
        self.release.wait(5)


class ServerTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.drop = root / "drop"
        self.drop.mkdir()
        self.config = Config(
            admin_password_hash=generate_password_hash(PASSWORD), secret_key=SECRET,
            run_time=datetime.strptime("07:00", "%H:%M").time(), data_dir=root / "data",
            out_dir=root / "out", db_path=root / "state.db", credentials_file=root / "secrets" / "google.json",
            host="127.0.0.1", port=8050)
        self.build_calls = []
        self.app = create_app(self.config, build_fn=lambda d, o: self.build_calls.append(d))
        self.client = self.app.test_client()

    def tearDown(self):
        self.app.extensions["huft_engine"].join()
        self.app.extensions["huft_engine"].ledger.close()
        self.tmp.cleanup()

    def login(self, password=PASSWORD):
        return self.client.post("/api/login", json={"password": password})

    def state(self):
        return self.client.get("/api/settings/state").get_json()

    def add_local_folder(self):
        return self.client.post("/api/settings/folders", json={"kind": "local", "ref": str(self.drop), "label": "Drop"})

    def run_and_wait(self):
        r = self.client.post("/api/settings/run-now", json={})
        self.app.extensions["huft_engine"].join()
        return r


class TestAuth(ServerTestCase):
    def test_state_open_to_all_but_admin_false(self):
        r = self.client.get("/api/settings/state")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.get_json()["admin"])

    def test_wrong_password_401_and_no_cookie(self):
        r = self.login("nope")
        self.assertEqual(r.status_code, 401)
        self.assertNotIn("Set-Cookie", r.headers)
        self.assertFalse(self.state()["admin"])

    def test_right_password_sets_admin(self):
        self.assertEqual(self.login().status_code, 200)
        self.assertTrue(self.state()["admin"])

    def test_logout(self):
        self.login()
        self.client.post("/api/logout", json={})
        self.assertFalse(self.state()["admin"])

    def test_change_routes_need_login(self):
        calls = [("post", "/api/settings/folders", {"kind": "local", "ref": "x", "label": "x"}),
                 ("post", "/api/settings/folders/1/pause", {"paused": True}),
                 ("delete", "/api/settings/folders/1", None),
                 ("post", "/api/settings/run-now", {})]
        for method, url, body in calls:
            with self.subTest(url=url, method=method):
                r = getattr(self.client, method)(url, json=body)
                self.assertEqual(r.status_code, 401)

    def test_change_routes_refuse_form_posts(self):
        self.login()
        r = self.client.post("/api/settings/run-now", data={"x": "1"})
        self.assertEqual(r.status_code, 415)


class TestSettingsFlow(ServerTestCase):
    def test_add_folder_then_run_now_loads_file_and_state_shows_it_under_loaded(self):
        self.login()
        self.assertEqual(self.add_local_folder().status_code, 201)
        write_csv(self.drop / "QC_Offtake_Fact_Zepto.csv", [offtake_row()])
        self.assertEqual(self.run_and_wait().status_code, 202)
        s = self.state()
        self.assertEqual([f["name"] for f in s["files"]["loaded"]], ["QC_Offtake_Fact_Zepto.csv"])
        self.assertEqual(s["files"]["loaded"][0]["report_label"], "Sales (offtake)")
        self.assertEqual(s["last_run"]["loaded"], 1)
        self.assertEqual(len(self.build_calls), 1)
        self.assertEqual(s["folders"][0]["label"], "Drop")

    def test_unrecognised_file_shows_under_not_loaded_with_reason(self):
        self.login()
        self.add_local_folder()
        (self.drop / "odd.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        self.run_and_wait()
        item = self.state()["files"]["not_loaded"][0]
        self.assertEqual(item["name"], "odd.csv")
        self.assertIn("do not match", item["reason"])

    def test_pause_and_remove_folder(self):
        self.login()
        fid = self.add_local_folder().get_json()["id"]
        self.client.post(f"/api/settings/folders/{fid}/pause", json={"paused": True})
        self.assertTrue(self.state()["folders"][0]["paused"])
        self.assertEqual(self.client.delete(f"/api/settings/folders/{fid}").status_code, 200)
        self.assertEqual(self.state()["folders"], [])

    def test_add_folder_rejects_bad_input(self):
        self.login()
        for body in ({"kind": "ftp", "ref": "x"}, {"kind": "drive", "ref": ""}, {"kind": "local"}):
            with self.subTest(body=body):
                self.assertEqual(self.client.post("/api/settings/folders", json=body).status_code, 400)

    def test_drive_link_is_turned_into_folder_id(self):
        self.login()
        self.client.post("/api/settings/folders", json={
            "kind": "drive", "ref": "https://drive.google.com/drive/folders/1AbC_dEf-123?usp=sharing", "label": ""})
        folder = self.state()["folders"][0]
        self.assertEqual(folder["ref"], "1AbC_dEf-123")
        self.assertEqual(folder["label"], "Drive folder 1AbC_dEf-123")

    def test_run_now_twice_second_gets_409(self):
        slow = SlowBuild()
        app = create_app(self.config, build_fn=slow)
        client = app.test_client()
        client.post("/api/login", json={"password": PASSWORD})
        client.post("/api/settings/folders", json={"kind": "local", "ref": str(self.drop), "label": "Drop"})
        write_csv(self.drop / "a.csv", [offtake_row()])
        self.assertEqual(client.post("/api/settings/run-now", json={}).status_code, 202)
        deadline = time.time() + 5
        while slow.calls == 0 and time.time() < deadline:
            time.sleep(0.02)
        self.assertTrue(client.get("/api/settings/state").get_json()["running"])
        second = client.post("/api/settings/run-now", json={})
        self.assertEqual(second.status_code, 409)
        self.assertEqual(second.get_json()["error"], "A run is already in progress.")
        slow.release.set()
        app.extensions["huft_engine"].join()
        self.assertFalse(client.get("/api/settings/state").get_json()["running"])
        app.extensions["huft_engine"].ledger.close()

    def test_state_marks_schedule_inactive(self):
        # create_app without schedule=True (as in tests): the daily run is off; main() switches it on
        self.assertEqual(self.state()["schedule"], {"run_time": "07:00", "active": False, "next_run": None})

    def test_secret_key_and_hash_never_in_any_response(self):
        self.login()
        self.add_local_folder()
        body = self.client.get("/api/settings/state").get_data(as_text=True)
        for secret in (SECRET, self.config.admin_password_hash, "google.json"):
            self.assertNotIn(secret, body)


class TestStaticFiles(ServerTestCase):
    def test_root_redirects_to_dashboard(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r.headers["Location"].endswith("/site/index.html"))

    def test_static_site_served_and_data_folder_not_reachable(self):
        self.assertEqual(self.client.get("/site/index.html").status_code, 200)
        for url in ("/data/QC_Product_Master.csv", "/site/../data/QC_Product_Master.csv",
                    "/site/..%2Fdata%2FQC_Product_Master.csv", "/site/../config.toml"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)


class TestCompressedSummaries(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.site = root / "site"
        (self.site / "summaries").mkdir(parents=True)
        self.file = self.site / "summaries" / "sales.json"
        self.body = b'{"rows": [' + b"1, 2, 3, " * 500 + b"4]}"
        self.file.write_bytes(self.body)
        config = Config(
            admin_password_hash="", secret_key=SECRET,
            run_time=datetime.strptime("07:00", "%H:%M").time(), data_dir=root / "data",
            out_dir=root / "out", db_path=root / "state.db", credentials_file=root / "g.json",
            host="127.0.0.1", port=8050)
        self.app = create_app(config, build_fn=lambda d, o: None, site_dir=self.site)
        self.client = self.app.test_client()

    def tearDown(self):
        self.app.extensions["huft_engine"].ledger.close()
        self.tmp.cleanup()

    def test_summary_json_sent_compressed_when_asked(self):
        r = self.client.get("/site/summaries/sales.json", headers={"Accept-Encoding": "gzip, deflate"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers["Content-Encoding"], "gzip")
        self.assertIn("Accept-Encoding", r.headers["Vary"])
        self.assertTrue(r.headers["Content-Type"].startswith("application/json"))
        self.assertEqual(gzip.decompress(r.get_data()), self.body)
        self.assertLess(len(r.get_data()), len(self.body))

    def test_summary_json_plain_when_not_asked(self):
        r = self.client.get("/site/summaries/sales.json", headers={"Accept-Encoding": "identity"})
        self.assertEqual(r.status_code, 200)
        self.assertNotIn("Content-Encoding", r.headers)
        self.assertEqual(r.get_data(), self.body)
        r.close()

    def test_compressed_copy_refreshes_after_rebuild(self):
        headers = {"Accept-Encoding": "gzip"}
        first = self.client.get("/site/summaries/sales.json", headers=headers)
        self.assertEqual(gzip.decompress(first.get_data()), self.body)
        new_body = b'{"rows": [9, 9, 9]}'
        old = self.file.stat()
        self.file.write_bytes(new_body)
        os.utime(self.file, ns=(old.st_atime_ns, old.st_mtime_ns + 5_000_000_000))
        second = self.client.get("/site/summaries/sales.json", headers=headers)
        self.assertEqual(gzip.decompress(second.get_data()), new_body)

    def test_compression_does_not_open_other_paths(self):
        (self.site.parent / "secret.json").write_text("{}", encoding="utf-8")
        headers = {"Accept-Encoding": "gzip"}
        for url in ("/site/summaries/missing.json", "/site/summaries/../../secret.json",
                    "/site/summaries/..%2F..%2Fsecret.json", "/site/summaries/%2E%2E/%2E%2E/secret.json"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url, headers=headers).status_code, 404)


class TestConfig(unittest.TestCase):
    def test_load_reads_values_and_resolves_paths_against_config_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "config.toml"
            p.write_text('[admin]\npassword_hash = "h"\nsecret_key = "s"\n'
                         '[engine]\nrun_time = "06:30"\ndata_dir = "data"\n', encoding="utf-8")
            c = load(p)
            self.assertEqual((c.admin_password_hash, c.secret_key, c.run_time.hour, c.run_time.minute), ("h", "s", 6, 30))
            self.assertEqual(c.data_dir, Path(tmp) / "data")
            self.assertEqual(c.db_path, Path(tmp) / "engine" / "state.db")

    def test_example_config_loads(self):
        c = load(Path(__file__).resolve().parents[2] / "config.example.toml")
        self.assertEqual(c.run_time.hour, 7)


class TestDriveFolderId(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(drive_folder_id("https://drive.google.com/drive/u/0/folders/XYZ_9-a"), "XYZ_9-a")
        self.assertEqual(drive_folder_id("  XYZ_9-a  "), "XYZ_9-a")
        self.assertEqual(drive_folder_id("https://drive.google.com/open?id=XYZ"), "XYZ")


if __name__ == "__main__":
    unittest.main()
