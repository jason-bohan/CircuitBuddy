"""Local dashboard protocol tests; synthetic artifacts never prove a real firmware pass."""
from http.client import HTTPConnection
import importlib.util
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from urllib.request import Request, urlopen
from urllib.error import HTTPError

MODULE = Path(__file__).resolve().parents[1] / "tools/emulation_dashboard/dashboard.py"
spec = importlib.util.spec_from_file_location("dashboard", MODULE)
dashboard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dashboard)


class LocalDashboard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        folder = Path(self.tmp.name)
        self.server = dashboard.ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Handler)
        self.server.runs = type("SampleRuns", (), {
            "root": folder, "state": {"status": "Idle"}, "starts": 0,
            "snapshot": lambda x: dict(x.state),
        })()
        def start():
            runner = self.server.runs
            if runner.state["status"] == "Running":
                return False
            runner.starts += 1
            runner.state = {"status": "Running", "id": "latest"}
            return True
        self.server.runs.start = start
        self.worker = Thread(target=self.server.serve_forever, daemon=True)
        self.worker.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join()
        self.tmp.cleanup()

    def request(self, url, origin=None, post=False):
        headers = {"Origin": origin} if origin else {}
        req = Request(self.base + url, method="POST" if post else "GET", headers=headers)
        try:
            response = urlopen(req, timeout=2)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.read()

    def test_requires_loopback_host_and_exact_origin(self):
        client = HTTPConnection("127.0.0.1", self.server.server_port, timeout=2)
        try:
            client.request("GET", "/", headers={"Host": "example.invalid"})
            resp = client.getresponse()
            self.assertEqual(resp.status, 403)
            resp.read()
        finally:
            client.close()
        self.assertEqual(self.request("/api/run", post=True)[0], 403)
        self.assertEqual(self.request("/api/run", "https://example.invalid", True)[0], 403)
        self.assertEqual(self.server.runs.starts, 0)

    def test_deduplicates_run_and_rejects_stale_or_unlisted_artifacts(self):
        self.assertEqual(json.loads(self.request("/api/run")[1])["status"], "Idle")
        self.assertEqual(self.request("/api/run", self.base, True)[0], 202)
        self.assertEqual(self.request("/api/run", self.base, True)[0], 409)
        self.assertEqual(self.server.runs.starts, 1)
        folder = self.server.runs.root / "latest"
        folder.mkdir()
        (folder / "runner.log").write_text("verified test log")
        (folder / "rhythm.bin").write_text("not an API artifact")
        self.assertEqual(self.request("/runs/latest/runner.log")[0], 404)
        self.server.runs.state = {"status": "Blocked", "id": "latest", "files": ["runner.log"]}
        self.assertEqual(self.request("/runs/latest/runner.log"), (200, b"verified test log"))
        self.assertEqual(self.request("/runs/older/runner.log")[0], 404)
        self.assertEqual(self.request("/runs/latest/rhythm.bin")[0], 404)

    def test_png_requires_exact_frame_size(self):
        ppm = self.server.runs.root / "lcd.ppm"
        ppm.write_bytes(b"P6\n240 240\n255\n" + bytes(240 * 240 * 3))
        self.assertTrue(dashboard.lcd_png(ppm).startswith(b"\x89PNG\r\n\x1a\n"))
        ppm.write_bytes(b"P6\n240 240\n255\n")
        with self.assertRaises(ValueError):
            dashboard.lcd_png(ppm)


if __name__ == "__main__":
    unittest.main()
