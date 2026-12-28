"""Synthetic verification of native-retention probe decisions, not guest proof."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools/emulation_dashboard"))
sys.path.insert(0, str(ROOT / "tools/rhythm-renode"))

import native_retention_probe as probe
from live_usb_bridge import encode_midi_bytes_to_usb_packets
from rhythm_card import SyntheticCard, reply


class Card(SyntheticCard):
    def __init__(self, allow=False):
        super().__init__({"name": "Probe", "slots": (0,)},
                         pack=1, project_slot=0, pack_name="01_CB Probe")
        self.projects[0] = (probe.SOURCE_NAME, probe.native_project("Probe", slots=(0,)))
        self.samples[0] = ("00_Seed.wav", probe.wav(4800))
        self.accept_writes = True
        self.allow = allow

    def _write(self, cmd, body):
        up = self._upload
        if cmd == 1 and body[8:9] == [probe.PROJECT] and not self.allow:
            return [reply(5, [0] * 11 + [9])]
        if up and cmd == 7 and body[:3] == up["ident"] and up["ident"][0] == probe.PROJECT:
            if not self._valid_upload(up):
                return [reply(5, [0] * 11 + [9])]
            self.projects[up["ident"][2]] = (bytes(body[3:]).decode(), bytes(up["data"]))
            self._upload = None
            return [reply(4, [])]
        return super()._write(cmd, body)


def files(card):
    return probe.StrictFiles(lambda m: card.answer(m) or [], list)


class NativeCopyProbe(unittest.TestCase):
    def test_disposable_copy_exact_source_and_destination(self):
        card = Card(allow=True)
        old = dict(card.projects)
        pcm = dict(card.samples)
        report = probe.copy_once(files(card))
        self.assertEqual(report["state"], "warm-copy-verified")
        self.assertEqual(card.projects[0], old[0])
        self.assertEqual(card.projects[1], (probe.TARGET_NAME, old[0][1]))
        self.assertEqual(card.samples, pcm)
        self.assertIsNotNone(probe.inspect(files(card), complete=True))
        fresh = Card()
        fresh.projects = dict(card.projects)
        fresh.samples = dict(card.samples)
        self.assertIsNotNone(probe.inspect(files(fresh), complete=True))
        self.assertTrue(probe.audit_after_copy(files(fresh))["verified"])
        fresh.projects[1] = (probe.TARGET_NAME, b"wrong")
        self.assertIsNone(probe.inspect(files(fresh), complete=True))
        audit = probe.audit_after_copy(files(fresh))
        self.assertFalse(audit["verified"])
        self.assertTrue(audit["source_project_exact"])
        self.assertTrue(audit["source_pcm_exact"])
        self.assertFalse(audit["target_exact"])

    def test_partial_or_duplicate_directory_never_writes(self):
        for duplicate in (False, True):
            card = Card(allow=True)
            answer = card.answer

            def damaged(msg, answer=answer, card=card, duplicate=duplicate):
                rows = answer(msg)
                if msg[7:10] == [11, probe.PROJECT, card.pack] and rows:
                    return rows + [rows[-1]] if duplicate else rows[:1]
                return rows

            card.answer = damaged
            self.assertEqual(probe.copy_once(files(card))["state"], "preflight-refused")
            self.assertFalse(card.writes)

    def test_wrong_source_crc_never_writes(self):
        card = Card(allow=True)
        card.bad_crc.add((probe.PROJECT, card.pack, 0))
        self.assertEqual(probe.copy_once(files(card))["state"], "preflight-refused")
        self.assertFalse(card.writes)

    def test_usb_pacing_preserves_one_complete_frame(self):
        class Guest:
            def __init__(self):
                self.batches = []

            def send_usb_midi(self, packets, **_):
                self.batches.append(list(packets))
                if bytes.fromhex(packets[-1])[0] in (5, 6, 7):
                    return encode_midi_bytes_to_usb_packets(reply(4, []))
                return []

            def tick(self, *_):
                return []

        guest = Guest()
        msg = [0xF0, *([34] * 300), 0xF7]
        self.assertEqual(probe.guest_files(guest, 16)._send(msg), [reply(4, [])])
        self.assertTrue(all(len(batch) <= 16 for batch in guest.batches))
        self.assertEqual([packet for batch in guest.batches for packet in batch],
                         encode_midi_bytes_to_usb_packets(msg))

    def test_wav_control_uses_separate_empty_pcm_slot(self):
        card = Card()
        original = dict(card.projects)
        report = probe.copy_once(files(card), kind=probe.WAV)
        self.assertEqual(report["state"], "warm-copy-verified")
        self.assertEqual(card.projects, original)
        self.assertEqual(card.samples[1], (probe.PCM_TARGET_NAME, card.samples[0][1]))
        self.assertTrue(probe.audit_after_copy(files(card), kind=probe.WAV)["verified"])

    def test_refusal_never_claims_copy(self):
        card = Card()
        self.assertEqual(probe.copy_once(files(card))["state"], "copy-unverified")
        self.assertNotIn(1, card.projects)
        audit = probe.audit_after_copy(files(card))
        self.assertFalse(audit["verified"])
        self.assertTrue(audit["source_project_exact"])
        self.assertEqual(audit["target_status"], "not-listed")

    def test_occupied_target_never_writes(self):
        card = Card(allow=True)
        card.projects[1] = ("Already.ncs", card.projects[0][1])
        self.assertEqual(probe.copy_once(files(card))["state"], "preflight-refused")
        self.assertFalse(card.writes)


if __name__ == "__main__":
    unittest.main()
