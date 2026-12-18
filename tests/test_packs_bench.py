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

        class Guest:
            def open(self):
                calls.append(("open", self))
                if not release.wait(5):
                    raise RuntimeError("Test timed out")
                if sum(action == "open" for action, _ in calls) == 2:
                    raise RuntimeError("Guest unavailable")
                return {"status": "Blocked", "session_open": True, "png_bytes": b"test LCD", "packs": []}

            def transport(self, action):
                calls.append((action, self))
                return {"status": "Passed", "session_open": True}

            def refresh(self):
                calls.append(("refresh", self))
                return {"status": "Blocked", "session_open": True}

            def close(self):
                calls.append(("close", self))

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.packs = PacksRun(Guest)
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
                sid = first["session_id"]
                for action in ("play", "stop", "refresh"):
                    self.assertEqual(request(sid + "/" + action, post=True)[0], 202)
                    self.assertEqual(finished()["session_id"], sid)
                self.assertEqual([act for act, _ in calls], ["open", "play", "stop", "refresh"])
                self.assertEqual(len({guest for _, guest in calls}), 1)
                release.clear()
                self.assertNotEqual(request("open", post=True)[1]["id"], first["id"])
                self.assertEqual(request(frame)[0], 404)
                release.set()
                failure = finished()
                self.assertEqual(failure["status"], "Failed")
                self.assertFalse(failure["capture"])
                self.assertEqual(request(sid + "/stop", post=True)[0], 409)
                self.assertEqual([act for act, _ in calls][-3:], ["close", "open", "close"])
            finally:
                release.set()
                server.shutdown()
                service.join()
                server.packs.close()
