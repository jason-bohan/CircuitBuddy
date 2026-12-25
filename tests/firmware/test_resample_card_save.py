"""FM-1 Resample takes saved straight to the Rhythm card, over an earlier take (#669,
firmware/resample-card-save.h).

The hosted FM-1 records a short local take, then talks to a scripted Rhythm: settings
(pack 1), the pack listing, then an acknowledgement for every step of the write, in the
order the real file service sends them (in-place rewrite: bench result on #662)."""
import struct
import unittest
import zlib
from itertools import pairwise

from test_buddy_play_knob_file import ack, sent_messages, unpack7
from test_chord_engine import run
from test_direct_rhythm import HOST, PREFIX, file_read, frame, nib

# HOME, SEL opens the engine list; the third local pick is Resample (cb_page 6).
RESAMPLE = ["tap HOME", "tap SEL", "spin SELECT 2", "tap SEL", "expect cb_page 6", "wait 450"]
TAKE = ["tap REC", "key 7 down", "wait 300", "key 7 up", "tap REC", "wait 50"]
FRAMES = 8448                                   # what TAKE records on the host
OUT = FRAMES * 320 // 147                       # the same take at 48 kHz
SIZE = 44 + 2 * OUT
BLOCKS = (SIZE + 8191) // 8192
RS_IDLE, RS_READING, RS_PICK = 0, 1, 2
DR_TAKE_WRITE = 14


def pack_listing(rows):
    script = frame(PREFIX + [4]) + frame(PREFIX + [11, 5, 1, len(rows) % 128, len(rows) // 128])
    for slot, name in rows:
        script += frame(PREFIX + [12, 5, 1, slot, *name.encode()])
    return script


def pack_settings(pack):
    return frame(PREFIX[:6] + [9, *range(8), *([0] * 10), pack])


def open_list(rows, pack=1):
    """SAVE, then answer the settings query and the listing of the loaded pack."""
    reply = pack_settings(pack)
    return ["tap SAVE", "wait 40", "expect take_phase 1"] + reply + ["wait 40"] + pack_listing(rows) + ["wait 40"]


def confirm(pack=1, rows=None):
    """Second SAVE rechecks the pack, and reads the destination again."""
    script = ["tap SAVE", "wait 300"] + pack_settings(pack) + ["wait 40"]
    if rows is not None:
        script += pack_listing(rows) + ["wait 40"]
    return script


def confirm_new(rows):
    """These scripted packs have samples but no saved projects. Answer both
    independent native directory queries before the final settings/PCM check.
    The linked tests additionally exercise full nonempty native project reads."""
    native_empty = frame(PREFIX + [4]) + frame(PREFIX + [11, 3, 1, 0, 0])
    return (confirm(rows=rows) + ["wait 300", "expect direct_job 30"] + native_empty
            + ["wait 300", "expect direct_job 30"] + native_empty
            + ["wait 300", "expect direct_job 12"] + pack_settings(1) + ["wait 40", "expect direct_job 13"]
            + pack_listing(rows) + ["wait 40", f"expect direct_job {DR_TAKE_WRITE}"])


def write_acks(target):
    handle = [5, 1, target]
    script = ack() + ["wait 40"] + ack(*nib(0), *handle)
    for block in range(1, BLOCKS + 1):
        script += ["wait 400"] + ack(*nib(block), *handle)
    script += ["wait 60"] + ack(*nib(BLOCKS + 1), *handle) + ["wait 60"] + ack(*handle) + ["wait 60"]
    return script


class ResampleCardSave(unittest.TestCase):
    def play(self, script, ok=True):
        out, _, midi = run(["wait 60", *HOST, "wait 40", *RESAMPLE, *TAKE, f"expect take_frames {FRAMES}", *script])
        if ok:
            self.assertEqual(out.returncode, 0, (out.stdout + out.stderr)[-3000:])
        return out, midi

    def verified(self, script, target, number=1):
        """Replay the deterministic take's actual outbound bytes, not an invented CRC."""
        _, midi = self.play(script + ["expect take_phase 9"])
        sent = sent_messages(midi)
        # A script may contain a previous verified take. Replay only this upload.
        last = max(i for i, m in enumerate(sent) if m[:1] == [1] and m[12:13] == [1])
        blocks = [m for m in sent[last:] if m[:1] == [2]]
        data = b"".join(unpack7(m[12:]) for m in blocks)
        self.assertEqual(len(data), SIZE)
        name = f"{target:02}_CB Take {number:02}.wav"
        return (script + pack_listing([(target, name)]) + file_read(5, target, data)
                + ["wait 60", "expect take_phase 11", "expect direct_job 12"]
                + pack_settings(1) + ["wait 60", "expect take_phase 0"])

    def written(self, midi):
        sent = sent_messages(midi)
        header = next(m for m in sent if m[:1] == [1] and m[12:13] == [1])
        blocks = [m for m in sent if m[:1] == [2]]
        data = b"".join(unpack7(m[12:]) for m in blocks)
        crc = next(m for m in sent if m[:1] == [3])
        rename = next(m for m in sent if m[:1] == [7])
        return sent, header, blocks, data, crc, rename

    def check_file(self, midi, target, name):
        sent, header, blocks, data, crc, rename = self.written(midi)
        self.assertEqual(header[9:12], [5, 1, target])
        self.assertEqual(int("".join(f"{d:x}" for d in header[13:21]), 16), SIZE)
        self.assertEqual(len(data), SIZE)
        self.assertEqual([int("".join(f"{d:x}" for d in m[1:9]), 16) for m in blocks], list(range(1, BLOCKS + 1)))
        self.assertTrue(all(m[9:12] == [5, 1, target] for m in blocks))
        self.assertEqual(int("".join(f"{d:x}" for d in crc[1:9]), 16), BLOCKS + 1)
        self.assertEqual(int("".join(f"{d:x}" for d in crc[12:20]), 16), zlib.crc32(data))
        self.assertEqual(rename[1:4], [5, 1, target])
        self.assertEqual(bytes(rename[4:]).decode(), name)
        order = [m[0] for m in sent if m[0] in (2, 3, 7) or (m[0] == 1 and m[12:13] == [1])]
        self.assertEqual(order[-(BLOCKS + 3):], [1] + [2] * BLOCKS + [3, 7])   # named last, after the CRC
        self.assertNotIn([4, 1], [m[:2] for m in sent])                       # never a delete
        # A 48 kHz mono 16-bit WAV with the take in it.
        self.assertEqual(data[:4], b"RIFF")
        self.assertEqual(struct.unpack_from("<I", data, 4)[0], SIZE - 8)
        self.assertEqual(data[8:16], b"WAVEfmt ")
        self.assertEqual(struct.unpack_from("<IHHIIHH", data, 16), (16, 1, 1, 48000, 96000, 2, 16))
        self.assertEqual(data[36:40], b"data")
        self.assertEqual(struct.unpack_from("<I", data, 40)[0], 2 * OUT)
        pcm = struct.unpack_from(f"<{OUT}h", data, 44)
        self.assertGreater(max(abs(v) for v in pcm), 1000)
        # Upsampled, not stepped: neighbouring samples move by far less than the take's swing.
        self.assertLess(max(abs(a - b) for a, b in pairwise(pcm)), max(abs(v) for v in pcm))
        return sent

    def test_first_save_writes_a_new_take_into_the_first_empty_slot(self):
        rows = [(0, "00_Kick.wav"), (1, "01_Snare.wav"), (3, "03_Ember Bass.wav")]
        script = open_list(rows) + ["expect take_phase 2", "expect take_choices 1", "expect take_pick 0",
                                     *confirm_new(rows), f"expect direct_job {DR_TAKE_WRITE}"] + write_acks(2)
        _, midi = self.play(self.verified(script, 2) + ["expect direct_job 0"])
        sent = self.check_file(midi, 2, "02_CB Take 01.wav")
        header = next(i for i,m in enumerate(sent) if m[:1] == [1] and m[12:13] == [1])
        self.assertEqual([m for m in sent[:header] if m[:2] == [11,3]], [[11,3,1,2]]*2)
        self.assertEqual([m for m in sent[:header] if m[:2] == [11,5]], [[11,5,1,2]]*3)

    def test_sel_picks_an_earlier_cb_take_and_save_rewrites_it_in_place(self):
        rows = [(0, "00_CB Take 03.wav"), (1, "01_Snare.wav"), (4, "04_cb take 07.WAV")]
        script = open_list(rows) + ["expect take_choices 3", "expect take_pick 0",
                                    "spin SELECT 2", "wait 20", "expect take_pick 2",
                                    *confirm(rows=rows)] + write_acks(4)
        _, midi = self.play(self.verified(script, 4, 7))
        self.check_file(midi, 4, "04_CB Take 07.wav")

    def test_the_next_save_starts_on_the_take_saved_last(self):
        rows = [(0, "00_Kick.wav"), (1, "01_CB Take 01.wav")]
        after = rows + [(2, "02_CB Take 02.wav")]
        first = self.verified(open_list(rows) + ["expect take_choices 2", *confirm_new(rows)] + write_acks(2), 2, 2)
        second = first + ["wait 300"] + TAKE + open_list(after) + ["expect take_choices 3", "expect take_pick 2", *confirm(rows=after)] + write_acks(2)
        _, midi = self.play(self.verified(second, 2, 2))
        names = [bytes(m[4:]).decode() for m in sent_messages(midi) if m[:1] == [7]]
        self.assertEqual(names, ["02_CB Take 02.wav", "02_CB Take 02.wav"])

    def test_local_redo_does_not_follow_changed_take_number(self):
        rows = [(0, "00_Kick.wav"), (1, "01_CB Take 01.wav")]
        changed = rows + [(2, "02_CB Take 07.wav")]
        first = self.verified(open_list(rows) + confirm_new(rows) + write_acks(2), 2, 2)
        second = first + ["wait 300"] + TAKE + open_list(changed) + ["expect take_pick 0",
                                                                    *confirm_new(changed)] + write_acks(3)
        _, midi = self.play(self.verified(second, 3, 8))
        names = [bytes(m[4:]).decode() for m in sent_messages(midi) if m[:1] == [7]]
        self.assertEqual(names, ["02_CB Take 02.wav", "03_CB Take 08.wav"])

    def test_new_number_is_unique_beyond_the_replacement_window(self):
        rows = [(i, f"{i:02}_CB Take {i+1:02}.wav") for i in range(17)]
        script = open_list(rows) + ["expect take_choices 17", "expect take_pick 0",
                                    *confirm_new(rows)] + write_acks(17)
        _, midi = self.play(self.verified(script, 17, 18))
        self.check_file(midi, 17, "17_CB Take 18.wav")

    def test_other_samples_are_never_offered(self):
        rows = [(0, "00_My Take 03.wav"), (1, "01_CB Take 3.wav"), (2, "02_CB Takes 04.wav"), (3, "03_Kick CB Take 05.wav")]
        self.play(open_list(rows) + ["expect take_choices 1"])

    def test_a_full_pack_without_cb_takes_writes_nothing(self):
        rows = [(i, f"{i:02d}_Hit {i}.wav") for i in range(128)]
        _, midi = self.play(open_list(rows) + ["expect take_phase 0", "wait 300", "tap SAVE", "wait 40", "expect take_phase 1"])
        self.assertFalse([m for m in sent_messages(midi) if m[:1] in ([1], [2], [7])])

    def test_any_other_button_cancels_the_pick(self):
        rows = [(0, "00_CB Take 01.wav")]
        _, midi = self.play(open_list(rows) + ["expect take_phase 2", "tap PLAY", "wait 20", "expect take_phase 0",
                                               "expect cb_page 6"])
        self.assertFalse([m for m in sent_messages(midi) if m[:1] in ([1], [2], [7])])

    def test_rec_is_ignored_while_the_take_streams(self):
        acks = write_acks(1)
        mid = acks.index("wait 400")
        script = open_list([(0, "00_Kick.wav")]) + confirm_new([(0, "00_Kick.wav")]) + acks[:mid]
        script += ["wait 100", "tap REC", "wait 100", f"expect take_frames {FRAMES}", "expect take_phase 6"] + acks[mid:]
        _, midi = self.play(self.verified(script, 1))
        self.check_file(midi, 1, "01_CB Take 01.wav")

    def test_the_factory_pack_is_refused(self):
        _, midi = self.play(["tap SAVE", "wait 40"] + frame(PREFIX[:6] + [9, *range(8), *([0] * 10), 0]) + ["wait 40",
                            "expect take_phase 0", "expect direct_job 0"])
        self.assertFalse([m for m in sent_messages(midi) if m[:1] == [64] or m[:1] == [1]])

    def test_destination_filled_after_new_slot_pick_is_refused(self):
        rows = [(0, "00_Kick.wav")]
        _, midi = self.play(open_list(rows) + confirm() + pack_listing(rows + [(1, "01_User.wav")])
                            + ["wait 80", "expect direct_job 0", "expect take_phase 0", f"expect take_frames {FRAMES}"])
        self.assertFalse([m for m in sent_messages(midi) if m[:1] in ([1], [2], [3], [7])])

    def test_replacement_changed_to_user_sample_is_refused(self):
        rows = [(0, "00_CB Take 03.wav")]
        _, midi = self.play(open_list(rows) + ["spin SELECT 1", "expect take_pick 1"] + confirm()
                            + pack_listing([(0, "00_User.wav")])
                            + ["wait 80", "expect direct_job 0", "expect take_phase 0", f"expect take_frames {FRAMES}"])
        self.assertFalse([m for m in sent_messages(midi) if m[:1] in ([1], [2], [3], [7])])

    def test_replacement_must_still_be_same_numbered_take(self):
        rows = [(0, "00_CB Take 03.wav")]
        for changed in ([], [(0, "00_CB Take 04.wav")]):
            with self.subTest(changed=changed):
                _, midi = self.play(open_list(rows) + ["spin SELECT 1", "expect take_pick 1"]
                                    + confirm(rows=changed) + ["expect direct_job 0", "expect take_phase 0"])
                self.assertFalse([m for m in sent_messages(midi) if m[:1] in ([1], [2], [3], [7])])

    def test_new_name_claimed_elsewhere_does_not_silently_rename(self):
        rows = [(0, "00_Kick.wav")]
        _, midi = self.play(open_list(rows) + confirm(rows=rows + [(4, "04_CB Take 01.wav")])
                            + ["expect direct_job 0", "expect take_phase 0"])
        self.assertFalse([m for m in sent_messages(midi) if m[:1] in ([1], [2], [3], [7])])

    def test_incomplete_confirmation_list_times_out_without_header(self):
        rows = [(0, "00_Kick.wav")]
        _, midi = self.play(open_list(rows) + confirm() + frame(PREFIX + [4])
                            + frame(PREFIX + [11, 5, 1, 2, 0]) + frame(PREFIX + [12, 5, 1, 0, *b"00_Kick.wav"])
                            + ["wait 4100", "expect take_phase 0", "expect direct_job 0"])
        self.assertFalse([m for m in sent_messages(midi) if m[:1] in ([1], [2], [3], [7])])

    def test_clock_during_confirmation_refuses_write_and_late_rows(self):
        rows = [(0, "00_Kick.wav")]
        _, midi = self.play(open_list(rows) + confirm() + ["usbh pkt 0ff80000", "wait 80"]
                            + pack_listing(rows) + ["expect direct_job 0", "expect take_phase 0"])
        self.assertFalse([m for m in sent_messages(midi) if m[:1] in ([1], [2], [3], [7])])

    def test_explicit_stop_with_idle_clock_permits_save(self):
        rows = [(0, "00_Kick.wav")]
        script = ["usbh pkt 0ffc0000", "usbh pkt 0ff80000", "wait 20"] + open_list(rows) + confirm_new(rows) + write_acks(1)
        _, midi = self.play(self.verified(script, 1) + ["expect direct_job 0"])
        self.check_file(midi, 1, "01_CB Take 01.wav")

    def test_pack_switch_after_confirmation_but_before_header_refuses(self):
        rows = [(0, "00_Kick.wav")]
        _, midi = self.play(open_list(rows) + confirm_new(rows) + pack_settings(2) + ack()
                            + ["wait 80", "expect direct_job 0", "expect take_phase 0"])
        self.assertFalse([m for m in sent_messages(midi) if m[:1] in ([1], [2], [3], [7])])

    def test_save_while_clock_without_start_is_refused(self):
        _, midi = self.play(["usbh pkt 0ff80000", "wait 20", "tap SAVE", "wait 40", "expect take_phase 0", "expect direct_job 0"])
        self.assertFalse([m for m in sent_messages(midi) if m[:1] in ([64], [1], [2], [3], [7])])

    def test_silent_unknown_clock_does_not_authorize_save(self):
        _, midi = self.play(["usbh pkt 0ff80000", "wait 2300", "tap SAVE", "wait 40",
                            "expect take_phase 0", "expect direct_job 0"])
        self.assertFalse([m for m in sent_messages(midi) if m[:1] in ([64], [1], [2], [3], [7])])

    def test_a_pack_switch_before_confirm_refuses_any_writes(self):
        _, midi = self.play(open_list([(0, "00_Kick.wav")]) + confirm(2)
                            + ["expect direct_job 0", "expect take_phase 0", f"expect take_frames {FRAMES}"])
        self.assertFalse([m for m in sent_messages(midi) if m[:1] in ([1], [2], [3], [7])])

    def test_a_pack_switch_during_save_cannot_retarget_a_block(self):
        old = [5, 1, 1]
        new = [5, 2, 1]
        script = open_list([(0, "00_Kick.wav")]) + confirm_new([(0, "00_Kick.wav")])
        script += ack() + ["wait 40"] + pack_settings(2) + ["wait 40"] + ack(*nib(0), *new)
        script += ["wait 40"] + ack(*nib(0), *old)
        for block in range(1, BLOCKS + 1):
            script += ["wait 400"] + ack(*nib(block), *old)
        script += ["wait 60"] + ack(*nib(BLOCKS + 1), *old) + ["wait 60"] + ack(*old) + ["wait 60"]
        _, midi = self.play(script + ["expect direct_job 0", "expect take_phase 0"])
        self.check_file(midi, 1, "01_CB Take 01.wav")

    def test_a_refused_header_stops_and_never_names(self):
        rows = [(0, "00_Kick.wav")]
        _, midi = self.play(open_list(rows) + confirm_new(rows) + ack() + ["wait 40"]
                            + frame(PREFIX + [5, *([0] * 11), 9]) + ["wait 40", "expect direct_job 0", "expect take_phase 0"])
        self.assertFalse([m for m in sent_messages(midi) if m[:1] in ([2], [7])])


if __name__ == "__main__":
    unittest.main()
