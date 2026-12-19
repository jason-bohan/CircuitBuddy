"""HTTP contract for the paired Packs runner, without a guest or physical devices."""
import hashlib
import json
from http.client import HTTPConnection
from pathlib import Path
import shutil
import struct
import sys
from threading import Event, Thread
from time import monotonic, sleep
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/emulation_dashboard"))
sys.path.insert(0, str(ROOT / "tools/rhythm-renode"))
import dashboard
from dashboard import Handler, ThreadingHTTPServer
from live_usb_bridge import DEFAULT_HOST_BIN, decode_usb_midi_sysex, encode_midi_bytes_to_usb_packets
from packs_run import PacksRun
import paired_packs
import rhythm_panel_transport
from rhythm_project_load import BenchPacksSession, PATTERN_START, PROJECT_SIZE, TRACK_STRIDE, extract_ruse_expected_notes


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

    def test_live_bench_adapter_wiring_and_renode_stage_forwarding(self):
        launched = []

        def fake_lines(cmd, cwd):
            launched.append((list(cmd), cwd))
            return "ok"

        with patch.object(paired_packs, "_Lines", side_effect=fake_lines):
            dashboard.wire_live_inventory_adapter()
            paired_packs._Lines(["node", "tools/emulation_dashboard/paired_packs_bridge.mjs"], ROOT)
            paired_packs._Lines(["node", "other.mjs"], ROOT)
        self.assertEqual(
            launched[0][0],
            ["node", "tools/rhythm-renode/pack_inventory_adapter.mjs"],
        )
        self.assertEqual(launched[1][0], ["node", "other.mjs"])

        guest = rhythm_panel_transport.make_guest(
            sd_image="/tmp/card.img",
            stage_dir="/tmp/stage-7474",
            renode_bin="/tmp/custom-renode",
        )
        self.assertEqual(guest.renode_bin, "/tmp/custom-renode")
        self.assertEqual(guest.stage_dir, Path("/tmp/stage-7474"))
        self.assertEqual(guest.sd_image, Path("/tmp/card.img").resolve())


class _BackbeatGuest:
    """Synthetic Rhythm 7474 guest supporting directory, project readback, and repeatable playback."""

    initial_packets = []
    enum_info = {"vid": "1235", "pid": "0138"}
    file_header = [240, 0, 32, 41, 1, 99, 3]

    def __init__(self, has_card=True):
        self.has_card = has_card
        self.playing = False
        self.active_pack = 0
        self.active_project = 1
        self.packs = [
            (0, "00_Buddy"),
            (1, "01_After"),
            (2, "02_Breeze"),
            (3, "03_Cedar"),
            (4, "04_Dusk"),
            (5, "05_Echo"),
        ]
        self.project_bytes = bytearray(PROJECT_SIZE)
        struct.pack_into("<4sI", self.project_bytes, 0, b"RUSE", PROJECT_SIZE)
        self.project_bytes[16:16 + len(b"Buddy Backbeat\0")] = b"Buddy Backbeat\0"
        self.project_bytes[PATTERN_START:PATTERN_START + 8] = bytes([0x24, 6, 1, 0x64, 7, 255, 0, 0])
        self.project_bytes[0x28CEC:0x28CEC + 8] = bytes([10, 11, 12, 13, 14, 15, 16, 17])

    def start(self):
        pass

    def close(self):
        pass

    def tick(self, ms):
        if self.playing and ms >= 200:
            return ["0ff80000", "0ff80000", "09902464"]
        return []

    def toggle_play(self):
        self.playing = not self.playing
        return ["0ffa0000" if self.playing else "0ffc0000"]

    @staticmethod
    def _pack_7bit(raw):
        out = bytearray()
        for i in range(0, len(raw), 7):
            chunk = raw[i:i + 7]
            hdr = 0
            for j, b in enumerate(chunk):
                if b & 0x80:
                    hdr |= 1 << j
            out.append(hdr)
            out.extend(b & 0x7F for b in chunk)
        return list(out)

    def send_usb_midi(self, packets, tick_ms=100):
        out = []
        i = 0
        while i < len(packets):
            pkt = bytes.fromhex(packets[i])
            cin = pkt[0] & 0x0F
            if cin == 0x0B and pkt[1] == 0xBF and pkt[2] == 0:
                self.active_pack = pkt[3]
                i += 1
                continue
            if cin == 0x0C and pkt[1] == 0xCF:
                self.active_project = pkt[2]
                out.extend(["0ccf{:02x}00".format(self.active_project)])
                i += 1
                continue
            break
        sysex_msgs = decode_usb_midi_sysex(packets[i:])
        for msg in sysex_msgs:
            if msg == [240, 0, 32, 41, 1, 99, 73, 247]:
                out.extend(encode_midi_bytes_to_usb_packets(
                    [240, 0, 32, 41, 1, 99, 9, *range(8), *([0] * 10), self.active_pack, 247]
                ))
            elif msg == [*self.file_header, 64, 247]:
                if not self.has_card:
                    out.extend(encode_midi_bytes_to_usb_packets(
                        [*self.file_header, 5, *([0] * 11), 3, 247]
                    ))
                else:
                    out.extend(encode_midi_bytes_to_usb_packets([*self.file_header, 4, 247]))
            elif msg == [*self.file_header, 65, 247]:
                out.extend(encode_midi_bytes_to_usb_packets([*self.file_header, 4, 247]))
            elif msg == [*self.file_header, 11, 2, 247]:
                out.extend(encode_midi_bytes_to_usb_packets(
                    [*self.file_header, 11, 2, len(self.packs), 247]
                ))
                for slot, name in self.packs:
                    out.extend(encode_midi_bytes_to_usb_packets(
                        [*self.file_header, 12, 2, slot, *name.encode("ascii"), 247]
                    ))
            elif msg == [*self.file_header, 11, 3, 0, 2, 247]:
                out.extend(encode_midi_bytes_to_usb_packets([*self.file_header, 11, 3, 0, 1, 0, 247]))
                out.extend(encode_midi_bytes_to_usb_packets(
                    [*self.file_header, 12, 3, 0, 0, *b"00_Buddy Backbeat", 247]
                ))
            elif msg[:7] == self.file_header and msg[7] == 1 and msg[16:19] == [3, 0, 0]:
                size_nibbles = [(PROJECT_SIZE >> (4 * s)) & 0x0F for s in range(7, -1, -1)]
                out.extend(encode_midi_bytes_to_usb_packets(
                    [*self.file_header, 1, *([0] * 8), 3, 0, 0, 1, *size_nibbles, 247]
                ))
            elif msg[:7] == self.file_header and msg[7] == 2:
                block = sum(v << (4 * (7 - idx)) for idx, v in enumerate(msg[8:16]))
                chunk = bytes(self.project_bytes[block * 8192:(block + 1) * 8192])
                kind = 3 if (block + 1) * 8192 >= PROJECT_SIZE else 2
                out.extend(encode_midi_bytes_to_usb_packets(
                    [*self.file_header, kind, *([0] * 8), 3, 0, 0, 1, *self._pack_7bit(chunk), 247]
                ))
        return out


class BenchEvidenceTests(unittest.TestCase):
    def make_session(self, packets=(), pack=0):
        from types import SimpleNamespace
        from unittest.mock import Mock
        session = BenchPacksSession()
        session.state.update(session_open=True, transport_state="Stopped")
        session._query_settings = Mock(return_value={"active_pack":pack,"channels":list(range(8))})
        session.guest = SimpleNamespace(tick=lambda _: packets)
        session.transport = Mock(side_effect=lambda action: {
            "transport_state":"Playing" if action=="play" else "Stopped"})
        return session

    def test_no_implicit_first_project_or_program_change_proof(self):
        from unittest.mock import Mock
        session = self.make_session()
        session._read_directory=Mock()
        session._read_project_bytes=Mock()
        session._observe_packets(["0ccf0000"])
        self.assertEqual(session.readback_project()["status"],"Blocked")
        session._read_directory.assert_not_called()
        session._read_project_bytes.assert_not_called()
        self.assertEqual(session.verify_playback()["status"],"Blocked")
        session.transport.assert_not_called()

    def test_pack_change_invalidates_evidence_even_when_slot_number_matches(self):
        session = self.make_session(pack=1)
        session.state.update(requested_project={"pack":0,"slot":0,"name":"Buddy Backbeat"},
                             saved_project={"pack":0,"slot":0,"name":"Buddy Backbeat"})
        result=session.verify_playback()
        self.assertEqual(result["status"],"Blocked")
        self.assertIsNone(result["requested_project"])
        self.assertIsNone(result["saved_project"])
        session.transport.assert_not_called()

    def test_transport_and_non_notes_never_verify_playback(self):
        for packets in ([], ["0ff80000", "0bb00764", "09902400"]):
            with self.subTest(packets=packets):
                session=self.make_session(packets)
                session.state["saved_project"]={"pack":0}
                result=session.verify_playback()
                self.assertEqual(result["status"],"Blocked")
                self.assertFalse(result["playback"]["verified"])
                self.assertEqual(result["playback"]["transport_passes"],2)
                self.assertEqual(result["playback"]["note_ons_per_pass"],[0,0])
                self.assertIn("no note-on",result["detail"])

    def test_notes_without_clock_are_diagnostic_not_verified(self):
        session=self.make_session(["09902464"])
        session.state["saved_project"]={"pack":0}
        result=session.verify_playback()
        self.assertEqual(result["status"],"Blocked")
        self.assertEqual(result["playback"]["note_ons_per_pass"],[1,1])
        self.assertEqual(result["playback"]["clocks_per_pass"],[0,0])
        self.assertIn("not yet verified",result["detail"])

    @staticmethod
    def _make_ruse_project(name, hits):
        image = bytearray(PROJECT_SIZE)
        struct.pack_into("<4sI", image, 0, b"RUSE", PROJECT_SIZE)
        encoded = name.encode("ascii") + b"\0"
        image[16:16 + len(encoded)] = encoded
        for step_idx, (track, note, vel) in enumerate(hits):
            pos = PATTERN_START + track * TRACK_STRIDE + step_idx * 8
            image[pos:pos + 8] = bytes([note, 6, 1, vel, 7, 255, 0, 0])
        return bytes(image)

    def test_staged_ab_projects_verify_matching_pattern_and_reject_mismatches(self):
        from unittest.mock import Mock
        proj_a = self._make_ruse_project("Project A", [(0, 36, 100)])
        proj_b = self._make_ruse_project("Project B", [(1, 48, 90)])

        self.assertEqual(extract_ruse_expected_notes(proj_a), [[0, 36]])
        self.assertEqual(extract_ruse_expected_notes(proj_b), [[1, 48]])

        # Load A and verify A's 2-pass pattern passes
        session_a = self.make_session(["0ff80000", "09902464"])
        session_a._read_project_bytes = Mock(return_value=proj_a)
        session_a.state["requested_project"] = {"pack": 0, "slot": 0, "name": "Project A"}
        self.assertEqual(session_a.readback_project()["status"], "Passed")
        res_a = session_a.verify_playback()
        self.assertEqual(res_a["status"], "Passed")
        self.assertTrue(res_a["playback"]["verified"])
        self.assertEqual(res_a["playback"]["transport_passes"], 2)
        self.assertEqual(res_a["playback"]["note_ons_per_pass"], [1, 1])
        self.assertEqual(res_a["playback"]["expected_notes"], [[0, 36]])

        # Load B and verify B's 2-pass pattern passes
        session_b = self.make_session(["0ff80000", "0991305a"])
        session_b._read_project_bytes = Mock(return_value=proj_b)
        session_b.state["requested_project"] = {"pack": 0, "slot": 1, "name": "Project B"}
        self.assertEqual(session_b.readback_project()["status"], "Passed")
        res_b = session_b.verify_playback()
        self.assertEqual(res_b["status"], "Passed")
        self.assertTrue(res_b["playback"]["verified"])
        self.assertEqual(res_b["playback"]["expected_notes"], [[1, 48]])

        # Checking A's emitted notes against loaded B is rejected
        session_mismatch = self.make_session(["0ff80000", "09902464"])
        session_mismatch._read_project_bytes = Mock(return_value=proj_b)
        session_mismatch.state["requested_project"] = {"pack": 0, "slot": 1, "name": "Project B"}
        self.assertEqual(session_mismatch.readback_project()["status"], "Passed")
        res_mismatch = session_mismatch.verify_playback()
        self.assertEqual(res_mismatch["status"], "Blocked")
        self.assertFalse(res_mismatch["playback"]["verified"])

        # Pass-to-pass pattern drift is rejected
        passes = iter([["0991305a"], ["09902464"]])
        session_drift = self.make_session()
        session_drift.guest.tick = lambda _: next(passes)
        session_drift._read_project_bytes = Mock(return_value=proj_b)
        session_drift.state["requested_project"] = {"pack": 0, "slot": 1, "name": "Project B"}
        self.assertEqual(session_drift.readback_project()["status"], "Passed")
        res_drift = session_drift.verify_playback()
        self.assertEqual(res_drift["status"], "Blocked")
        self.assertFalse(res_drift["playback"]["verified"])

        # Stale active_slot is rejected
        session_stale = self.make_session(["09902464"])
        session_stale._read_project_bytes = Mock(return_value=proj_a)
        session_stale.state["requested_project"] = {"pack": 0, "slot": 0, "name": "Project A"}
        self.assertEqual(session_stale.readback_project()["status"], "Passed")
        session_stale.state["active_slot"] = 1
        res_stale = session_stale.verify_playback()
        self.assertEqual(res_stale["status"], "Blocked")
        self.assertFalse(res_stale["playback"]["verified"])

        # Transport-only and velocity-zero note-ons are rejected even with expected_notes
        for bad_packets in (["0ff80000"], ["09902400"]):
            with self.subTest(bad_packets=bad_packets):
                session_bad = self.make_session(bad_packets)
                session_bad._read_project_bytes = Mock(return_value=proj_a)
                session_bad.state["requested_project"] = {"pack": 0, "slot": 0, "name": "Project A"}
                self.assertEqual(session_bad.readback_project()["status"], "Passed")
                res_bad = session_bad.verify_playback()
                self.assertEqual(res_bad["status"], "Blocked")
                self.assertFalse(res_bad["playback"]["verified"])

@unittest.skipUnless(DEFAULT_HOST_BIN.is_file() and (shutil.which("node") or shutil.which("node.exe")),
                     "build the native FM-1 and provide Node.js")
class BenchSessionWorkflowTests(unittest.TestCase):
    def test_stop_refresh_page2_rescan_backbeat_readback_and_playback_http(self):
        guest = _BackbeatGuest(has_card=True)

        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.packs = PacksRun(lambda: BenchPacksSession(
                guest_factory=lambda **_: guest,
                transport_driver=lambda g, _action: g.toggle_play(),
            ))
            service = Thread(target=server.serve_forever)
            service.start()

            def post_and_wait(path):
                conn = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
                origin = f"http://127.0.0.1:{server.server_port}"
                try:
                    conn.request("POST", "/api/packs/" + path, headers={"Origin": origin})
                    resp = conn.getresponse()
                    body = json.loads(resp.read())
                    self.assertEqual(resp.status, 202, body)
                finally:
                    conn.close()
                deadline = monotonic() + 15
                while monotonic() < deadline:
                    conn = HTTPConnection("127.0.0.1", server.server_port, timeout=10)
                    try:
                        conn.request("GET", "/api/packs/status", headers={"Origin": origin})
                        status = json.loads(conn.getresponse().read())
                    finally:
                        conn.close()
                    if status["status"] != "Running":
                        return status
                    sleep(0.02)
                self.fail(f"Timed out waiting for {path}")

            try:
                opened = post_and_wait("open")
                self.assertTrue(opened["session_open"], opened)
                self.assertEqual(opened["status"], "Blocked")
                sid = opened["session_id"]

                stopped = post_and_wait(f"{sid}/stop")
                self.assertEqual(stopped["transport_state"], "Stopped")

                page1 = post_and_wait(f"{sid}/refresh")
                self.assertEqual(page1["status"], "Passed", page1)
                self.assertEqual(page1["page"], 0)
                self.assertEqual(page1["total_packs"], 6)
                self.assertEqual(page1["pack_names"], ["00_Buddy", "01_After", "02_Breeze", "03_Cedar"])

                page2 = post_and_wait(f"{sid}/next_page")
                self.assertEqual(page2["status"], "Passed", page2)
                self.assertEqual(page2["page"], 1)
                self.assertEqual(page2["pack_names"], ["04_Dusk", "05_Echo"])

                rescan = post_and_wait(f"{sid}/refresh")
                self.assertEqual(rescan["status"], "Passed", rescan)
                self.assertEqual(rescan["page"], 1)
                self.assertEqual(rescan["pack_names"], ["04_Dusk", "05_Echo"])

                back = post_and_wait(f"{sid}/prev_page")
                self.assertEqual(back["status"], "Passed", back)
                self.assertEqual(back["page"], 0)
                self.assertEqual(back["pack_names"], ["00_Buddy", "01_After", "02_Breeze", "03_Cedar"])

                loaded = post_and_wait(f"{sid}/load_backbeat")
                self.assertEqual(loaded["status"], "Blocked", loaded)
                self.assertIn("active-project proof",loaded["detail"])
                self.assertNotIn("active_project",loaded)
                self.assertEqual(loaded["saved_project"]["name"], "Buddy Backbeat")
                self.assertEqual(loaded["saved_project"]["slot"], 0)
                self.assertEqual(loaded["saved_project"]["pack"], 0)

                readback = post_and_wait(f"{sid}/read_project")
                self.assertEqual(readback["status"], "Passed", readback)
                self.assertEqual(
                    readback["saved_project"]["sha256"],
                    hashlib.sha256(guest.project_bytes).hexdigest(),
                )

                playback = post_and_wait(f"{sid}/verify_playback")
                self.assertEqual(playback["status"], "Passed", playback)
                self.assertTrue(playback["playback"]["verified"])
                self.assertEqual(playback["playback"]["transport_passes"], 2)
                self.assertEqual(playback["playback"]["note_ons_per_pass"], [1, 1])
                self.assertEqual(playback["playback"]["expected_notes"], [[0, 36]])
                self.assertIn("Verified 2/2", playback["detail"])
                self.assertEqual(playback["playback"]["clocks_per_pass"], [2, 2])
                self.assertEqual(playback["transport_state"], "Stopped")
            finally:
                server.shutdown()
                service.join()
                server.packs.close()

    def test_no_names_without_card(self):
        guest = _BackbeatGuest(has_card=False)
        session = BenchPacksSession(
            guest_factory=lambda **_: guest,
            transport_driver=lambda g, _action: g.toggle_play(),
        )
        try:
            opened = session.open()
            self.assertTrue(opened["session_open"], opened)
            session.transport("stop")
            refreshed = session.refresh()
            self.assertEqual(refreshed["status"], "Blocked")
            self.assertEqual(refreshed["packs"], [])
            self.assertEqual(refreshed["pack_names"], [])
        finally:
            session.close()
