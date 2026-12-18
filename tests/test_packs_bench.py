"""HTTP contract for the paired Packs runner, without a guest or physical devices."""
import json
from http.client import HTTPConnection
from pathlib import Path
import sys
from threading import Event, Thread
from time import monotonic, sleep
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/emulation_dashboard"))
from dashboard import Handler, ThreadingHTTPServer
from packs_run import PacksRun


class PacksBench(unittest.TestCase):
    def test_current_frame_only_and_one_guest_per_open(self):
        release = Event()
        calls = []

        def exercise():
            calls.append(True)
            if not release.wait(5):
                raise RuntimeError("Test timed out")
            if len(calls) == 2:
                raise RuntimeError("Guest unavailable")
            return {"status": "Blocked", "png_bytes": b"test LCD", "packs": []}

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.packs = PacksRun(exercise)
            service = Thread(target=server.serve_forever)
            service.start()

            def request(path, post=False, local=True):
                conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                origin = f"http://127.0.0.1:{server.server_port}" if local else "http://elsewhere.invalid"
                try:
                    conn.request("POST" if post else "GET", "/api/packs/" + path, headers={"Origin": origin})
                    response = conn.getresponse()
                    body = response.read()
                    return response.status, (json.loads(body) if response.getheader("Content-Type") ==
                                             "application/json" else body)
                finally:
                    conn.close()

            def finished():
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    status = request("status")[1]
                    if status["status"] != "Running":
                        return status
                    sleep(.01)
                self.fail("Packs run did not finish")

            try:
                self.assertEqual(request("open", post=True, local=False)[0], 403)
                code, first = request("open", post=True)
                self.assertEqual(code, 202)
                self.assertEqual(request("open", post=True)[1]["id"], first["id"])
                release.set()
                frame = "lcd/" + first["id"] + ".png"
                self.assertEqual(finished()["status"], "Blocked")
                self.assertEqual(request(frame), (200, b"test LCD"))
                release.clear()
                self.assertNotEqual(request("open", post=True)[1]["id"], first["id"])
                self.assertEqual(request(frame)[0], 404)
                release.set()
                failure = finished()
                self.assertEqual(failure["status"], "Failed")
                self.assertFalse(failure["capture"])
                self.assertEqual(len(calls), 2)
            finally:
                release.set()
                server.shutdown()
                service.join()
