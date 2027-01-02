"""Disconnect the linked host during named SAVE and replay late USB replies."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_song_native_save_handshake_hub as native

READY, SENT, READBACK, REFUSED, UNKNOWN, UNVERIFIED = range(2, 8)


class NativeSaveDisconnect(native.NativeSaveHub):
    managed = True

    def disconnect(self, c, requests, terminal, *late):
        sent = list(requests)
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
        c.pump(150)
        self.assertEqual(c.fm1_value("direct_connected"), 0)
        self.assert_idle(c, terminal)

        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail")))
        c.pump(500)
        self.assertEqual(c.fm1_value("direct_connected"), 1)
        c._hub_in([0xfc])
        c._hub_in([0xcf, 5])
        # Replay inside the original READY lease and wait past the outer
        # deadline to catch both immediate publication and delayed retries.
        c.pump(100)
        c._hub_in(native.PREFIX + [1] + requests[0][9:])
        for frame in late:
            c._hub_in(frame)
        c.pump(7000)
        self.assertEqual(requests, sent)
        self.assert_idle(c, terminal)

    def assert_idle(self, c, terminal):
        self.assertEqual(c.fm1_value("ns_phase"), terminal)
        for key in ("direct_job", "ns_preflight", "ns_editor", "ns_lease", "ns_held",
                    "ns_named_snap", "ns_committed", "ns_result"):
            self.assertEqual(c.fm1_value(key), 0, key)
        self.assertFalse(c.card.writes)

    def test_ready_disconnect_revokes_permission(self):
        c, requests = self.probe_ready(title=True)
        self.assertEqual(c.fm1_value("ns_phase"), READY)
        self.assertEqual(c.fm1_value("ns_editor"), 1)
        self.disconnect(c, requests, REFUSED)

    def test_sent_disconnect_leaves_outcome_unknown(self):
        c, requests, result, _ = self.delayed(title=True)
        self.assertEqual(c.fm1_value("ns_phase"), SENT)
        self.assertGreater(c.fm1_value("ns_named_snap"), 0)
        self.disconnect(c, requests, UNKNOWN, result)

    def test_readback_disconnect_rejects_late_crc(self):
        c, requests, result, _ = self.delayed(title=True)
        answer = c.card.answer
        footer = []

        def hold_crc(msg):
            replies = answer(msg)
            if msg[:8] == native.knobs.FILES + [1] and msg[16:19] == [3, 7, 5] and not footer:
                footer.append(replies[-1])
                return replies[:-1]
            return replies

        c.card.answer = hold_crc
        c._hub_in(result)
        c.pump(200)
        self.assertEqual(footer[0][:8], native.knobs.FILES + [3])
        self.assertEqual(c.fm1_value("ns_phase"), READBACK)
        self.assertNotEqual(c.fm1_value("direct_job"), 0)
        self.assertGreater(c.fm1_value("ns_lease"), 0)
        self.disconnect(c, requests, UNVERIFIED, result, *footer)


for _name in dir(native.NativeSaveHub):
    if _name.startswith("test_") and _name not in NativeSaveDisconnect.__dict__:
        setattr(NativeSaveDisconnect, _name, None)
