"""CI self-check for tools/emulation_dashboard/rhythm_file_replace_probe.py (#662).

The probe itself needs the Renode 7474 guest on the bench PC. Here it runs
against tools/rhythm_card.py's synthetic card, taught the write half of the
file service under two policies, so the probe's encoding and its reading of
each answer are checked without a guest."""
import sys
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tools/emulation_dashboard"))
import rhythm_card
import rhythm_file_replace_probe as probe


class WritableCard(rhythm_card.SyntheticCard):
    """Accepts 01/02/03/07 writes. replace=False refuses a header to an occupied slot (code 9)."""

    def __init__(self, replace):
        super().__init__({"name": "Probe", "slots": (0,), "samples": []}, pack=1, pack_name="01_CB Probe")
        self.samples = {0: ("00_Seed.wav", probe.wav(4800))}
        self.replace, self.pending = replace, None

    def answer(self, msg):
        cmd, body = msg[7], list(msg[8:-1])
        if not self.session or cmd not in (1, 2, 3, 7) or (cmd == 1 and body[11:12] == [2]):
            return super().answer(msg)
        file = body[8:11] if cmd != 7 else body[:3]
        slot = file[2]
        if cmd == 1:
            if slot in self.samples and not self.replace:
                return [rhythm_card.reply(5, [0] * 11 + [9])]
            self.pending = {"file": file, "size": probe.nibbles(body[12:20]), "data": bytearray()}
            return [rhythm_card.reply(4, body[:8] + file)]
        if cmd == 2:
            self.pending["data"] += bytes(_decode(body[11:]))
            return [rhythm_card.reply(4, body[:8] + file)]
        if cmd == 3:
            data = bytes(self.pending["data"])
            if len(data) != self.pending["size"] or zlib.crc32(data) != probe.nibbles(body[11:19]):
                return [rhythm_card.reply(5, [0] * 11 + [7])]
            self.samples[slot] = (self.samples.get(slot, ("",))[0], data)
            return [rhythm_card.reply(4, body[:8] + file)]
        name = bytes(body[3:]).decode()
        if slot not in self.samples:
            return [rhythm_card.reply(5, [0] * 11 + [4])]
        self.samples[slot] = (name, self.samples[slot][1])
        return [rhythm_card.reply(4, [0] * 8 + file)]


def _decode(encoded):
    """encode_block's inverse: a high-bit byte, then up to seven low bytes."""
    out = []
    for i in range(0, len(encoded), 8):
        hi, low = encoded[i], encoded[i + 1:i + 8]
        out += [b | ((hi >> j) & 1) << 7 for j, b in enumerate(low)]
    return out


def run(card):
    def send(msg):
        return card.answer(msg) or []
    return probe.probe(probe.Files(send, list))


class ProbeSelfCheck(unittest.TestCase):
    def test_encoding_round_trips(self):
        data = bytes(range(256)) * 3
        self.assertEqual(bytes(_decode(probe.encode_block(data))), data)

    def test_new_file_lands_in_an_empty_slot(self):
        ev = run(WritableCard(replace=False))
        self.assertEqual(ev["session"], "ack")
        self.assertEqual(ev["pack"], 1)
        self.assertEqual(ev["new_slot"]["name"], "ack")
        self.assertTrue(ev["new_reads_back"])
        self.assertIn("01_CB Knobs.wav", ev["samples_after_new"].values())
        self.assertTrue(ev["seed_intact"])

    def test_refused_overwrite_is_reported_with_its_code(self):
        ev = run(WritableCard(replace=False))
        self.assertEqual(ev["overwrite_same_length"]["header"], "refused 9")
        self.assertEqual(ev["after_same_length"], "old")

    def test_replace_in_place_is_reported(self):
        ev = run(WritableCard(replace=True))
        self.assertEqual(ev["overwrite_same_length"]["crc"], "ack")
        self.assertEqual(ev["after_same_length"], "new")
        self.assertEqual(ev["after_longer"], "new")
        self.assertEqual(ev["rename"], "ack")
        self.assertIn("01_CB Knobs 2.wav", ev["samples_end"].values())

    def test_a_refused_session_stops_the_probe(self):
        ev = probe.probe(probe.Files(lambda m: [rhythm_card.reply(5, [0] * 11 + [3])] if m[7] == 64 else [],
                                     list))
        self.assertEqual(ev["session"], "refused 3")
        self.assertNotIn("new_slot", ev)


if __name__ == "__main__":
    unittest.main()
