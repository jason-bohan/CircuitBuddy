"""Buddy Play knobs saved to and loaded from the Rhythm card (#662, firmware/buddy-play-knob-file.h).

The hosted FM-1 talks to a scripted Rhythm: each reply is queued in the order the
real file service sends it (bench result on #662: an occupied slot is rewritten in
place, and every step is acknowledged)."""
import re
import struct
import unittest
import zlib

from test_chord_engine import run
from test_direct_rhythm import HOST, PREFIX, file_read, frame, native_project, nib
from test_native_blunt import pack_listing

BEACON = "usbh pkt 0aab7e56"
PROJECT = 4                     # Program Change 4 on channel 16: the file is "CB Knobs 05-GGGG.wav"
DEFAULTS = [127, 0, 0, 0, 0, 38, 127, 38, 0, 0, 0, 100, 64, 0, 127, 0, 0, 0]
CUTOFF = 0


def name_hash(name):
    h = 2166136261
    for c in name.lower().encode():
        h = ((h ^ c) * 16777619) & 0xFFFFFFFF
    return (h >> 16) ^ (h & 0xFFFF)


def session_row(knobs, pairs=0, voices=0):
    """buddy-play-knobs.h bp_remember_knobs: 18 seven-bit knobs, a used bit, then Pairs/Voices."""
    row = bytearray(17)
    for i, v in enumerate(knobs):
        bit = i * 7
        row[bit // 8] |= (v << (bit % 8)) & 255
        if bit % 8 > 1:
            row[bit // 8 + 1] |= v >> (8 - bit % 8)
    row[15] |= 128
    row[16] = voices | (4 if pairs else 0)
    return bytes(row)


def knob_file(rows, gen=1, version=1, pair=None):
    """A knob file; version 2 (#1014) adds a 12-byte Parts pairing record
    before the rows, version 3 (what the FM-1 writes) a 16-byte one that
    ends with the saved Rhythm project's CRC-32."""
    payload = b"CBK1" + bytes([version, len(rows)]) + struct.pack("<H", gen)
    if version >= 2:
        payload += pair if pair is not None else bytes(12 if version == 2 else 16)
    payload += b"".join(struct.pack("<H", name_hash(n)) + r for n, r in rows)
    fmt = struct.pack("<HHIIHH", 1, 1, 48000, 96000, 2, 16)
    body = (b"WAVEfmt " + struct.pack("<I", 16) + fmt + b"cbks" + struct.pack("<I", len(payload)) + payload
            + (b"\0" if len(payload) % 2 else b"") + b"data" + struct.pack("<I", 4800) + bytes(4800))
    return b"RIFF" + struct.pack("<I", len(body)) + body


NATIVE = bytes(native_project())    # the saved project 05 the knob SAVE reads first (v3 record)
# What a SAVE here records: no Parts read (bit 0 clear), project CRC read (bit 1).
WRITTEN_PAIR = bytes([2]) + bytes(11) + struct.pack("<I", zlib.crc32(NATIVE))


def native_reply():
    """The knob SAVE's one read of the saved Rhythm project, for its CRC."""
    out = []
    for i, line in enumerate(file_read(3, PROJECT, NATIVE)):
        out.append(line)
        if i % 30 == 29:
            out.append(BEACON)
    return out + ["wait 60"]


def open_pack(rows):
    """Connect, confirm project PROJECT, choose tracks with 08blunt.mod and turn PRESETS."""
    return (HOST + [f"usbh midi CF {PROJECT:02X} 00", "wait 30", BEACON, "wait 35", "turn PRESET 1",
                    "wait 50", "expect cb_page 18"]
            + frame(PREFIX[:6] + [9, 0, 1, 2, 3, 4, 10, 6, 7, *([0] * 10), 1]) + pack_listing(rows))


def save_settings():
    """Independent active-pack settings response before opening a file session."""
    return frame(PREFIX[:6]+[9,0,1,2,3,4,10,6,7,*([0]*10),1])+["wait 60"]


def save_listing(rows):
    script = save_settings()+pack_listing(rows)
    # Scripted fixtures have no saved native projects on the card. The
    # joined hub regressions separately serve complete real native files.
    copies = sum(bool(re.search(r"CB Knobs 05-\d{4}\.wav$", name, re.IGNORECASE)) for _, name in rows)
    if copies < 2 and len(rows) < 128:
        empty = frame(PREFIX+[4])+frame(PREFIX+[11,3,1,0,0])
        script += ["wait 300", BEACON]+empty+["wait 300", BEACON]+empty
        script += ["wait 300", BEACON]+save_settings()+pack_listing(rows)
    return script


def confirm_save(rows, target, generation, cutoff=55):
    """Fresh settings, directory, exact byte read and final active-pack response."""
    new_name=f"{target:02}_CB Knobs 05-{generation:04}.wav"
    refreshed=[(slot,name) for slot,name in rows if slot!=target]+[(target,new_name)]
    expected=DEFAULTS.copy()
    expected[CUTOFF]=cutoff
    return (["wait 60", "expect direct_job 10"]
            + frame(PREFIX[:6]+[9,0,1,2,3,4,10,6,7,*([0]*10),1])
            + ["wait 60"]+pack_listing(refreshed)+["wait 60", "expect direct_job 9"]
            + read_reply(target,knob_file([("Ember Bass",session_row(expected))],gen=generation,version=3,pair=WRITTEN_PAIR))
            + ["wait 80", "expect direct_job 10"]
            + save_settings()
            + ["expect direct_job 0",f"expect knob_slot0 {target}",f"expect knob_gen0 {generation}"])


def sent_messages(midi):
    messages, current = [], []
    for triple in re.findall(r"ms: ([0-9A-F]{2} [0-9A-F]{2} [0-9A-F]{2}) -> USBH", midi):
        for value in bytes.fromhex(triple):
            if value == 240:
                current = [value]
            elif current:
                current.append(value)
                if value == 247:
                    messages.append(current)
                    current = []
    return [m[7:-1] for m in messages if m[:7] == PREFIX]


def unpack7(encoded):
    out = bytearray()
    for i in range(0, len(encoded), 8):
        hi = encoded[i]
        out += bytes(b | ((hi >> j) & 1) << 7 for j, b in enumerate(encoded[i + 1:i + 8]))
    return bytes(out)


def cutoffs(midi):
    return re.findall(r"ms: BA 1B ([0-9A-F]{2}) -> USBH", midi)


def read_reply(slot, data, bad_crc=False):
    """file_read with the module's heartbeat kept up (08blunt.mod beacons well within 1.5 s)."""
    out = []
    for i, line in enumerate(file_read(5, slot, data, bad_crc)):
        out.append(line)
        if i % 30 == 29:
            out.append(BEACON)
    return out


def ack(*body):
    return frame(PREFIX + [4, *body])


class KnobFile(unittest.TestCase):
    def play(self, script):
        out, _, midi = run(["wait 60", *script])
        self.assertEqual(out.returncode, 0, (out.stdout + out.stderr)[-3000:])
        return midi

    def test_presets_load_this_projects_newest_knob_file(self):
        rows = [(3, "03_Ember Bass.wav"), (9, "09_CB Knobs 05-0002.wav"),
                (11, "11_CB Knobs 05-0003.wav"), (12, "12_CB Knobs 06-0009.wav")]
        saved = DEFAULTS.copy()
        saved[CUTOFF] = 55
        midi = self.play(open_pack(rows) + ["wait 60", "expect knob_slot0 11", "expect knob_slot1 9", "expect bp_ready 0", "expect direct_job 9"]
                         + read_reply(11, knob_file([("Ember Bass", session_row(saved))], gen=3))
                         + ["wait 60", "expect direct_job 0", BEACON, "wait 60", "expect bp_ready 2"])
        reads = [m for m in sent_messages(midi) if m[:1] == [1]]
        self.assertEqual([m[9:12] for m in reads], [[5, 1, 11]])   # the newest, not 9 or project 6's
        self.assertIn("37", cutoffs(midi))
        self.assertNotIn("7F", cutoffs(midi))

    def test_a_bad_newest_file_falls_back_to_the_older_one(self):
        rows = [(3, "03_Ember Bass.wav"), (9, "09_CB Knobs 05-0002.wav"), (11, "11_CB Knobs 05-0003.wav")]
        older = DEFAULTS.copy()
        older[CUTOFF] = 40
        midi = self.play(open_pack(rows) + ["wait 60"]
                         + read_reply(11, knob_file([("Ember Bass", session_row(DEFAULTS))], gen=3), bad_crc=True)
                         + ["wait 300"]
                         + read_reply(9, knob_file([("Ember Bass", session_row(older))], gen=2))
                         + ["wait 60", BEACON, "wait 60", "expect bp_ready 2"])
        reads = [m[9:12] for m in sent_messages(midi) if m[:1] == [1]]
        self.assertEqual(reads, [[5, 1, 11], [5, 1, 9]])
        self.assertIn("28", cutoffs(midi))

    def recovery_save(self, older_readable=True, finish=False):
        """Open after a corrupt newest save, then try another SAVE on a fresh listing."""
        rows = [(3, "03_Ember Bass.wav"), (9, "09_CB Knobs 05-0002.wav"), (11, "11_CB Knobs 05-0003.wav")]
        saved = DEFAULTS.copy()
        saved[CUTOFF] = 40
        older = knob_file([("Ember Bass", session_row(saved))], gen=2)
        corrupt = knob_file([("Ember Bass", session_row(DEFAULTS))], gen=3)
        corrupt = corrupt[:44] + b"BAD!" + corrupt[48:]  # Transfer CRC still matches.
        script = open_pack(rows) + ["wait 60"] + read_reply(11, corrupt)
        script += ["wait 300"] + read_reply(9, older, bad_crc=not older_readable)
        script += ["wait 60", BEACON, "wait 60", "expect bp_ready 2",
                   "turn K1 15 5", "wait 40", "tap SAVE", "wait 40"]
        script += save_listing(rows) + ["wait 60"]
        script += read_reply(11, corrupt) + ["wait 300"]
        script += read_reply(9, older, bad_crc=not older_readable) + ["wait 300"]
        if older_readable:
            script += native_reply() + save_settings() + ack() + ["wait 40"] + ack(*nib(0), 5, 1, 11)
            script += ["wait 1000", BEACON, "wait 500"]
            if finish:
                script += ack(*nib(1), 5, 1, 11) + ["wait 100"]
                script += ack(*nib(2), 5, 1, 11) + ["wait 100"] + ack(5, 1, 11)
                script += confirm_save(rows,11,4)
            else:
                script += ["usbh unplug", "wait 60"]
        return self.play(script), rows, corrupt, older

    def test_interrupted_save_after_fallback_preserves_the_only_readable_copy(self):
        midi, rows, corrupt, older = self.recovery_save()
        sent = sent_messages(midi)
        targets = [m[11] for m in sent if m[:1] == [1] and m[12:13] == [1]]
        self.assertEqual(targets, [11])
        blocks = [m for m in sent if m[:1] == [2]]
        self.assertEqual([m[11] for m in blocks], targets)
        self.assertFalse([m for m in sent if m[:1] == [7]])
        # Simulate a torn file or a delivered block whose generation was never renamed.
        for damaged in (corrupt[:50], unpack7(blocks[0][12:])):
            with self.subTest(size=len(damaged)):
                files = {9: older, 11: corrupt}
                files[targets[0]] = damaged
                boot = self.play(open_pack(rows) + ["wait 60"] + read_reply(11, files[11])
                                 + ["wait 300"] + read_reply(9, files[9])
                                 + ["wait 60", BEACON, "wait 60", "expect bp_ready 2"])
                self.assertIn("28", cutoffs(boot))  # Recover the original Cutoff 40.

    def test_save_after_fallback_repairs_the_bad_copy_with_the_edited_knobs(self):
        midi, _, _, _ = self.recovery_save(finish=True)
        _, _, data, _, header, rename = self.written(midi)
        self.assertEqual(header[9:12], [5, 1, 11])
        self.assertEqual(bytes(rename[4:]).decode(), "11_CB Knobs 05-0004.wav")
        expected = DEFAULTS.copy()
        expected[CUTOFF] = 55
        self.assertEqual(data[70:87], session_row(expected))   # v3: rows after the 16-byte record

    def test_save_does_not_overwrite_either_copy_if_both_are_unreadable(self):
        midi, _, _, _ = self.recovery_save(older_readable=False)
        self.assertFalse([m for m in sent_messages(midi) if m[:1] == [1] and m[12:13] == [1]])

    def test_project_queue_during_save_verification_cancels_before_writing(self):
        rows = [(3, "03_Ember Bass.wav"), (9, "09_CB Knobs 05-0002.wav"), (11, "11_CB Knobs 05-0003.wav")]
        newest = knob_file([("Ember Bass", session_row(DEFAULTS))], gen=3)
        script = open_pack(rows) + ["wait 60"] + read_reply(11, newest)
        script += ["wait 60", BEACON, "wait 60", "expect bp_ready 2", "tap SAVE", "wait 40"]
        script += save_listing(rows) + ["wait 60", "expect direct_job 9", "usbh midi CF 45 00"]
        script += read_reply(11, newest) + ["wait 300", "expect direct_job 0"]
        messages = sent_messages(self.play(script))
        self.assertFalse([m for m in messages if m[:1] == [1] and m[12:13] == [1]])

    def clock_save_prefix(self, rows):
        return open_pack(rows) + ["wait 80", BEACON, "wait 40", "expect bp_ready 2",
                                  "turn K1 -72 5", "wait 40"]

    def test_save_refuses_unknown_clock_before_listing(self):
        rows = [(3, "03_Ember Bass.wav")]
        midi = self.play(self.clock_save_prefix(rows) + ["usbh pkt 0ff80000", "wait 20", "tap SAVE",
                         "wait 80", "expect direct_job 0"])
        self.assertEqual(sum(m[:1] == [64] for m in sent_messages(midi)), 1)

    def test_save_refuses_unknown_clock_after_silence(self):
        rows = [(3, "03_Ember Bass.wav")]
        midi = self.play(self.clock_save_prefix(rows) + ["usbh pkt 0ff80000", "wait 700", BEACON,
                         "wait 700", BEACON, "wait 900", BEACON, "wait 20", "expect bp_ready 2",
                         "tap SAVE", "wait 80", "expect direct_job 0"])
        self.assertEqual(sum(m[:1] == [64] for m in sent_messages(midi)), 1)
        self.assertFalse([m for m in sent_messages(midi) if m[:1] == [1] and m[12:13] == [1]])

    def test_clock_during_save_listing_retires_late_reply(self):
        rows = [(3, "03_Ember Bass.wav")]
        script = self.clock_save_prefix(rows) + ["tap SAVE", "wait 40"] + save_settings() + ["expect direct_job 10",
                  "usbh pkt 0ff80000", "wait 40"] + pack_listing(rows) + ["wait 60", "expect direct_job 0"]
        messages = sent_messages(self.play(script))
        self.assertFalse([m for m in messages if m[:1] == [1] and m[12:13] == [1]])

    def test_clock_before_write_header_refuses_late_open_ack(self):
        rows = [(3, "03_Ember Bass.wav")]
        script = self.clock_save_prefix(rows) + ["tap SAVE", "wait 40"] + save_listing(rows) + ["wait 40"] + native_reply() + save_settings()
        script += ["wait 30", "expect direct_job 11", "usbh pkt 0ff80000", "wait 20"] + ack()
        script += ["wait 60", "expect direct_job 0"]
        messages = sent_messages(self.play(script))
        self.assertFalse([m for m in messages if m[:1] == [1] and m[12:13] == [1]])

    def test_clock_during_backup_verification_refuses_without_fallback_write(self):
        rows = [(3, "03_Ember Bass.wav"), (9, "09_CB Knobs 05-0002.wav"), (11, "11_CB Knobs 05-0003.wav")]
        newest = knob_file([("Ember Bass", session_row(DEFAULTS))], gen=3)
        script = open_pack(rows) + ["wait 60"] + read_reply(11, newest)
        script += ["wait 60", BEACON, "wait 60", "expect bp_ready 2", "tap SAVE", "wait 40"]
        script += save_listing(rows) + ["wait 60", "expect direct_job 9", "usbh pkt 0ff80000", "wait 40"]
        script += read_reply(11, newest) + ["wait 300", "expect direct_job 0", "expect bp_ready 2"]
        messages = sent_messages(self.play(script))
        self.assertFalse([m for m in messages if m[:1] == [1] and m[12:13] == [1]])

    def test_explicit_stop_with_idle_clock_permits_new_save(self):
        rows = [(3, "03_Ember Bass.wav")]
        script = self.clock_save_prefix(rows) + ["usbh pkt 0ffc0000", "usbh pkt 0ff80000", "wait 20",
                  "tap SAVE", "wait 40", "expect direct_job 10"] + save_listing(rows) + ["wait 40"] + native_reply() + save_settings() + ["expect direct_job 11"]
        handle = [5, 1, 0]
        script += ack() + ["wait 40"] + ack(*nib(0), *handle) + ["wait 900", BEACON, "wait 600"]
        script += ack(*nib(1), *handle) + ["wait 60"] + ack(*nib(2), *handle) + ["wait 60"] + ack(*handle)
        script += confirm_save(rows,0,1)
        self.assertEqual(self.written(self.play(script))[-1][1:4], handle)

    def test_a_project_without_a_file_starts_from_the_defaults(self):
        midi = self.play(open_pack([(3, "03_Ember Bass.wav")]) + ["wait 60", BEACON, "wait 60", "expect bp_ready 2"])
        self.assertFalse([m for m in sent_messages(midi) if m[:1] == [1]])
        self.assertIn("7F", cutoffs(midi))

    def save(self, rows, target, refuse_header=False):
        """Turn Cutoff down, press SAVE and answer as the Rhythm does."""
        script = open_pack(rows) + ["wait 80", BEACON, "wait 40", "expect bp_ready 2", "turn K1 -72 5", "wait 40",
                                    "tap SAVE", "wait 40", "expect direct_job 10"]
        script += save_listing(rows) + ["wait 40"] + native_reply() + save_settings() + ["expect direct_job 11"]
        script += ack() + ["wait 40"]
        if refuse_header:
            script += frame(PREFIX + [5, *([0] * 11), 9]) + ["wait 40", "expect direct_job 0"]
            return self.play(script + [BEACON])
        handle = [5, 1, target]
        script += ack(*nib(0), *handle) + ["wait 1500", BEACON, "wait 1500", BEACON]
        script += ack(*nib(1), *handle) + ["wait 300"] + ack(*nib(2), *handle) + ["wait 60"] + ack(*handle)
        script += confirm_save(rows,target,1)+[BEACON]
        return self.play(script)

    def save_during_change(self, change, before_header_ack=False):
        rows = [(0, "00_Kick.wav"), (1, "01_Snare.wav"), (3, "03_Ember Bass.wav")]
        handle = [5, 1, 2]
        script = open_pack(rows) + ["wait 80", BEACON, "wait 40", "expect bp_ready 2", "turn K1 -72 5", "wait 40",
                                    "tap SAVE", "wait 40"]
        script += save_listing(rows) + ["wait 40"] + native_reply() + save_settings() + ["expect direct_job 11"]
        script += ack() + ["wait 40"]
        if before_header_ack:
            script += change + ["wait 40"]
            script += ack(*nib(0), 5, 2, 2) + ["wait 40"]
        script += ack(*nib(0), *handle) + ["wait 900", BEACON, "wait 500"]
        script += ack(*nib(1), *handle) + ["wait 60"]
        if not before_header_ack:
            script += change + ["wait 40"]
        script += ack(*nib(2), *handle) + ["wait 60"] + ack(*handle) + ["wait 60"]
        return self.play(script)

    def test_project_switch_before_rename_cannot_save_under_the_new_project(self):
        _, _, data, crc, _, rename = self.written(self.save_during_change(["usbh midi CF 05 00"]))
        self.assertEqual(bytes(rename[4:]), b"02_CB Knobs 05-0001.wav")
        self.assertEqual(int("".join(f"{d:x}" for d in crc[12:20]), 16), zlib.crc32(data))
        expected = DEFAULTS.copy()
        expected[CUTOFF] = 55
        self.assertEqual(data[70:87], session_row(expected))   # v3: rows after the 16-byte record

    def test_pack_switch_cannot_retarget_any_part_of_the_write(self):
        change = frame(PREFIX[:6] + [9, 0, 1, 2, 3, 4, 10, 6, 7, *([0] * 10), 2])
        _sent, block, _, crc, header, rename = self.written(self.save_during_change(change, True))
        self.assertEqual(header[9:12], [5, 1, 2])
        self.assertEqual(block[9:12], [5, 1, 2])
        self.assertEqual(crc[9:12], [5, 1, 2])
        self.assertEqual(rename[1:4], [5, 1, 2])

    def written(self, midi):
        sent = sent_messages(midi)
        block = next(m for m in sent if m[:1] == [2])
        data = unpack7(block[12:])
        crc = next(m for m in sent if m[:1] == [3])
        header = next(m for m in sent if m[:1] == [1] and m[12:13] == [1])
        rename = next(m for m in sent if m[:1] == [7])
        return sent, block, data, crc, header, rename

    def test_save_writes_a_checked_file_into_an_empty_slot_and_names_it_last(self):
        rows = [(0, "00_Kick.wav"), (1, "01_Snare.wav"), (3, "03_Ember Bass.wav")]
        midi = self.save(rows, target=2)
        sent, _, data, crc, header, rename = self.written(midi)
        self.assertEqual(header[9:12], [5, 1, 2])            # slot 2: the first the listing shows empty
        self.assertEqual(int("".join(f"{d:x}" for d in header[13:21]), 16), len(data))
        self.assertEqual(int("".join(f"{d:x}" for d in crc[12:20]), 16), zlib.crc32(data))
        self.assertEqual(bytes(rename[4:]).decode(), "02_CB Knobs 05-0001.wav")
        order = [m[0] for m in sent if m[0] in (2, 3, 7) or (m[0]==1 and m[12:13]==[1])]
        self.assertEqual(order[-4:], [1, 2, 3, 7])           # the name goes on after the CRC
        self.assertEqual(data[:4], b"RIFF")
        self.assertEqual(data[36:40], b"cbks")
        size = struct.unpack_from("<I", data, 40)[0]
        payload = data[44:44 + size]
        self.assertEqual(payload[:6], b"CBK1\x03\x01")      # version 3, one row
        self.assertEqual(struct.unpack_from("<H", payload, 6)[0], 1)
        self.assertEqual(payload[8:24], WRITTEN_PAIR)        # no Parts read here: not paired; project CRC
        expected = DEFAULTS.copy()
        expected[CUTOFF] = 55
        self.assertEqual(payload[24:26], struct.pack("<H", name_hash("Ember Bass")))
        self.assertEqual(payload[26:43], session_row(expected))
        self.assertNotIn([4, 1], [m[:2] for m in sent])      # never a delete or any other command

    def test_save_rewrites_the_older_of_two_files_and_counts_on(self):
        rows = [(3, "03_Ember Bass.wav"), (9, "09_CB Knobs 05-0007.wav"), (11, "11_CB Knobs 05-0008.wav")]
        out_midi = self.save_with_load(rows)
        _, _, _, _, header, rename = self.written(out_midi)
        self.assertEqual(header[9:12], [5, 1, 9])
        self.assertEqual(bytes(rename[4:]).decode(), "09_CB Knobs 05-0009.wav")

    def save_with_load(self, rows):
        newest = knob_file([("Ember Bass", session_row(DEFAULTS))], gen=8)
        script = open_pack(rows) + ["wait 60"] + read_reply(11, newest) + ["wait 80", BEACON, "wait 40", "expect bp_ready 2",
                                                                "turn K1 -72 5", "wait 40", "tap SAVE", "wait 40"]
        script += save_listing(rows) + ["wait 60"]
        script += read_reply(11, newest) + ["wait 60"] + native_reply() + save_settings() + ack() + ["wait 40"]
        handle = [5, 1, 9]
        script += ack(*nib(0), *handle) + ["wait 1500", BEACON, "wait 1500", BEACON]
        script += ack(*nib(1), *handle) + ["wait 300"] + ack(*nib(2), *handle) + ["wait 60"] + ack(*handle)
        script += confirm_save(rows,9,9)+["expect knob_slot1 11",BEACON]
        return self.play(script)

    def test_a_refused_write_keeps_the_old_files_and_never_renames(self):
        midi = self.save([(3, "03_Ember Bass.wav")], target=0, refuse_header=True)
        sent = sent_messages(midi)
        self.assertFalse([m for m in sent if m[:1] in ([2], [3], [7])])

    def test_no_confirmed_project_means_no_save_and_no_sysex(self):
        script = (HOST + [BEACON, "wait 35", "turn PRESET 1", "wait 50"]
                  + frame(PREFIX[:6] + [9, 0, 1, 2, 3, 4, 10, 6, 7, *([0] * 10), 1])
                  + pack_listing([(3, "03_Ember Bass.wav")])
                  + ["wait 80", BEACON, "turn K1 -10 5", "tap SAVE", "wait 60", "expect direct_job 0", BEACON])
        midi = self.play(script)
        self.assertFalse([m for m in sent_messages(midi) if m[:1] in ([1], [2], [7])])


if __name__ == "__main__":
    unittest.main()
