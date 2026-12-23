"""A synth Note grid through the whole route (#581, contract row BDY-03): with
Track 3 Bass assigned, Sample + number 3 opens its Note grid in the shipped
Buddy Grid module. Two pads in one column draw two pitches on the same step
(AB). Holding one and turning Length (knob 4) selects it (AA) and sends a gate
change (A8). The real bridge stores both pitches on that step, changes only the
held one's gate, and the compiled FM-1 shows the roll and the held note's gate.
Going back to the drum kit leaves the Bass patch as it was. Holding an onset and
tapping a later step on its row ties the note through that step (#614). With a
pad held, macro 1 moves its pitch (A6) and macro 2 its velocity (A7); a pitch
move onto a sibling's pitch is refused (#619). Nothing is written to the Rhythm
patterns.

NoteGridHubChain runs the same checks on the test hub, with no bridge: Track 3 Bass is picked on the FM-1, the
notes live in the FM-1 (firmware/hub-parts.h) and the checks read them there.

On an assigned WTS lane (contract row BDY-04, WTS half), a held hit's Scan is
locked from FM-1 K3 (SysEx 85) and SEL clears it; K2 keeps editing the held
note's velocity (#581)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import HUB, Chain, build_serve_host, lane_storage, node_ok, hub_covered  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

CB = [0xF0, 0x7D, 0x43, 0x42]
CB_ROLL, CB_KIT_OR_DRUM, CB_BASS = 10, (8, 11), 13   # FM-1 pages: piano roll; drum or Finger Drums; Bass
SAMPLE, NOTE, LENGTH = 8, 9, 3            # Rhythm buttons; zero-based macro knob
PITCH, VELOCITY = 0, 1                    # zero-based macros 1 and 2 on a held Note grid pad
C4_PAD, D4_PAD = 24, 8                    # step 1 of the Bass Note grid at base 60: C4 and D4
C4_STEP4_PAD = 27                         # C4's row, step 4
C4, D4 = 60, 62
SLOTS = "CircuitBuddy.Slots.7.5"
KICK_CARD = {"name": "Grid Kit", "slots": [0, 0, 0, 0, 0, 0, 0, 0],
             "samples": [{"id": 0, "name": "Kick.wav", "pcm": [(i * 7919) % 4000 - 2000 for i in range(300)]}]}


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class NoteGridChain(unittest.TestCase):
    on_hub = HUB                # NoteGridHubChain runs the same checks on the test hub in every run

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=cls.on_hub)

    def setUp(self):
        # Track 3 Bass, an empty phrase. On the hub the FM-1 shows a drum row only from a sample
        # it read from the card, so the card holds a Kick on Track 1.
        self.c = Chain(self.host, lane_storage(), card=KICK_CARD if self.on_hub else None, hub=self.on_hub)
        self.addCleanup(self.c.close)
        self.c.pump(1500)
        if self.c.hub:
            self.patch = self.pick_bass()
        else:
            self.patch = self.track3()["patch"]
        # Sample + number 3: Track 3's Note grid.
        self.c.rhythm_press(SAMPLE)
        self.c.pump(30)
        self.c.rhythm_tap(2)
        self.c.rhythm_press(SAMPLE, False)
        self.c.pump(300)
        if self.c.hub:              # the FM-1 opens the engine's page; Note opens its grid
            self.c.rhythm_tap(NOTE)
            self.c.pump(300)

    def pick_bass(self):
        """The test hub: Sample + 3, then Bass on the FM-1's engine picker. Returns its patch."""
        c = self.c
        c.rhythm_tap(SAMPLE)
        c.rhythm_tap(2)
        c.pump(200)
        c.fm1_turn("SELECT", 2)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(200)
        self.assertEqual(c.fm1_value("cb_page"), CB_BASS, c.hub_log_text())
        return self.hub_patch()

    def hub_patch(self):
        """The FM-1 keeps Track 3's engine and patch together: the engine still Bass stands in for it."""
        return self.c.fm1_value("track_kind3")

    def track3(self):
        return json.loads(self.c.bridge_storage()[SLOTS])[2]

    def hub_step1(self, field):
        """The test hub: Track 3's step 1 as {pitch: gate or velocity}, read from the FM-1."""
        out = {}
        for pitch in range(29, 104):
            value = self.c.fm1_value(f"hub_part_{field}_{pitch}")
            if value >= 0:
                out[pitch] = value
        return out

    def step1(self):
        """Track 3's step 1 as {pitch: gate}."""
        if self.c.hub:
            return self.hub_step1("gate")
        phrase = self.track3()["phrase"]
        notes = [phrase["notes"].get("0")] + phrase.get("chords", {}).get("0", [])
        return {n["pitch"]: n["gate"] for n in notes if n}

    def tap(self, pad):
        self.c.rhythm_pad(pad)
        self.c.pump(60)
        self.c.rhythm_pad(pad, 0)
        self.c.pump(100)

    def roll(self, since=0):
        """The bridge's latest FM-1 roll frame (cmd 64) since a point."""
        if self.c.hub:
            self.skipTest("unused on the hub")
        frames = [m for m in self.c.to_fm1[since:] if m[:5] == CB + [64]]
        self.assertTrue(frames, "the bridge sent the FM-1 its roll")
        return frames[-1]

    def test_two_pitches_in_one_column_and_length_on_the_held_one(self):
        c = self.c
        self.assertEqual(c.fm1_value("cb_page"), CB_ROLL, "the FM-1 opens Track 3's roll")
        since = len(c.to_fm1)
        self.tap(C4_PAD)
        self.tap(D4_PAD)
        self.assertEqual(self.step1(), {C4: 5, D4: 5}, "both pitches on step 1, default gate")
        if not c.hub:               # on the hub the FM-1 draws its own roll; there is no frame to read
            frame = self.roll(since)
            self.assertEqual(frame.count(C4), 1)
            self.assertEqual(frame.count(D4), 1)

        # Hold D4 only and turn Length up 16: the FM-1 reads the held note's gate.
        c.rhythm_pad(D4_PAD)
        c.pump(60)
        for msg in c.rhythm.knob(LENGTH, 16):
            c.to_bridge("rhythm", msg)
        c.pump(100)
        self.assertEqual(c.fm1_value("cb_detail_gate"), 21)
        self.assertEqual(c.fm1_value("cb_page"), CB_ROLL)
        c.rhythm_pad(D4_PAD, 0)
        c.pump(200)
        self.assertEqual(self.step1(), {C4: 5, D4: 21}, "only the held pitch's gate changed")
        self.assertEqual(c.rhythm.pattern_writes, [])

        # A Length turn with nothing held changes nothing.
        for msg in c.rhythm.knob(LENGTH, -16):
            c.to_bridge("rhythm", msg)
        c.pump(200)
        self.assertEqual(self.step1(), {C4: 5, D4: 21})

    def test_hold_an_onset_and_tap_a_later_step_ties_through_it(self):
        """#614: hold C4's onset about a third of a second, then tap step 4 on the same row."""
        c = self.c
        self.tap(C4_PAD)
        self.assertEqual(self.step1(), {C4: 5})
        c.rhythm_pad(C4_PAD)
        c.pump(450)                         # past the module's hold time
        c.rhythm_pad(C4_STEP4_PAD)
        c.pump(60)
        c.rhythm_pad(C4_STEP4_PAD, 0)
        c.pump(100)
        self.assertEqual(c.fm1_value("cb_detail_gate"), 24, "the FM-1 reads the tied gate while held")
        c.rhythm_pad(C4_PAD, 0)
        c.pump(300)
        if c.hub:
            self.assertEqual(self.step1(), {C4: 24}, "one C4 through step 4 (four sixteenths)")
            self.assertEqual(c.fm1_value("hub_part_notes"), 1, "no second attack")
        else:
            phrase = self.track3()["phrase"]
            self.assertEqual(phrase["notes"], {"0": {"pitch": C4, "velocity": 96, "gate": 24}},
                             "one C4 through step 4 (four sixteenths), no second attack")
            self.assertEqual(phrase.get("chords", {}), {})
        self.assertEqual(c.rhythm.pattern_writes, [])

    def notes1(self):
        """Track 3's step 1 as {pitch: velocity}."""
        if self.c.hub:
            return self.hub_step1("vel")
        phrase = self.track3()["phrase"]
        notes = [phrase["notes"].get("0")] + phrase.get("chords", {}).get("0", [])
        return {n["pitch"]: n["velocity"] for n in notes if n}

    def turn_held(self, pad, knob, delta):
        c = self.c
        c.rhythm_pad(pad)
        c.pump(60)
        since = len(c.to_fm1)
        for msg in c.rhythm.knob(knob, delta):
            c.to_bridge("rhythm", msg)
        c.pump(150)
        c.rhythm_pad(pad, 0)
        c.pump(200)
        return since

    def test_macro_1_moves_the_held_pitch_and_macro_2_its_velocity(self):
        """#619: Note grid pitch and velocity on a held pad, with a sibling on the same step."""
        c = self.c
        self.tap(C4_PAD)
        self.tap(D4_PAD)
        self.assertEqual(self.notes1(), {C4: 96, D4: 96})

        # Macro 1 up 2 on held D4: it becomes E4 and the FM-1 detail names E4 on step 1.
        since = self.turn_held(D4_PAD, PITCH, 2)
        self.assertEqual(self.notes1(), {C4: 96, D4 + 2: 96}, "only the held note moved")
        if not c.hub:
            frames = [m for m in c.to_fm1[since:] if m[:5] == CB + [64]]
            self.assertTrue(any(f[8] == 0 and f[9] == D4 + 2 for f in frames),
                            "the FM-1 roll's held note is E4 on step 1")

        # Macro 2 up 10 on C4: only C4's velocity rises; gates stay default.
        self.turn_held(C4_PAD, VELOCITY, 10)
        self.assertEqual(self.notes1(), {C4: 106, D4 + 2: 96})
        self.assertEqual(self.step1(), {C4: 5, D4 + 2: 5})

        # Macro 1 up 4 on C4 would land on E4, which step 1 already holds: the bridge keeps C4.
        self.turn_held(C4_PAD, PITCH, 4)
        self.assertEqual(self.notes1(), {C4: 106, D4 + 2: 96}, "no two notes share a pitch on one step")
        self.assertEqual(c.rhythm.pattern_writes, [])

    def test_back_to_the_drum_kit_keeps_the_bass_patch(self):
        c = self.c
        self.tap(C4_PAD)
        c.rhythm_press(SAMPLE)          # Sample + number 1: the drum kit
        c.pump(30)
        c.rhythm_tap(0)
        c.rhythm_press(SAMPLE, False)
        c.pump(300)
        self.assertIn(c.fm1_value("cb_page"), CB_KIT_OR_DRUM, c.hub_log_text() if c.hub else "")
        patch = self.hub_patch() if c.hub else self.track3()["patch"]
        self.assertEqual(patch, self.patch, "the Bass patch is unchanged")
        self.assertEqual(self.step1(), {C4: 5})
        self.assertEqual(c.rhythm.pattern_writes, [])



@unittest.skipIf(HUB, "NoteGridChain already runs on the test hub")
class NoteGridHubChain(NoteGridChain):
    """The Note grid with no bridge: Bass picked on the FM-1, the notes kept by the FM-1."""
    on_hub = True


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class WtsScanLockChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        storage = lane_storage()
        slots = json.loads(storage[SLOTS])
        slots[2] = {"type": 2, "patch": [40, 0, 90], "phrase": slots[2]["phrase"]}   # Track 3 WTS, Scan 40
        storage[SLOTS] = json.dumps(slots)
        self.c = Chain(self.host, storage)
        self.addCleanup(self.c.close)
        self.c.pump(1500)
        self.c.rhythm_press(SAMPLE)
        self.c.pump(30)
        self.c.rhythm_tap(2)
        self.c.rhythm_press(SAMPLE, False)
        self.c.pump(300)
        self.c.rhythm_pad(C4_PAD)
        self.c.pump(60)
        self.c.rhythm_pad(C4_PAD, 0)
        self.c.pump(100)

    def hit(self):
        return json.loads(self.c.bridge_storage()[SLOTS])[2]["phrase"]["notes"]["0"]

    def sent(self, cmd, since):
        return [f for f in self.c.fm1_out[since:] if f[:5] == CB + [cmd]]

    @hub_covered('test_hub_wts_scan_lock.HubWtsScanLock.test_wts_scan_lock_is_not_just_a_transient_lcd_value')
    def test_k3_locks_the_held_hits_scan_and_sel_clears_it(self):
        c = self.c
        self.assertEqual(c.fm1_value("cb_page"), CB_ROLL)
        c.rhythm_pad(C4_PAD)
        c.pump(100)
        since = len(c.fm1_out)
        c.fm1_turn("K3", 5)
        c.pump(200)
        self.assertEqual(self.sent(85, since), [CB + [85, 2, 0, C4, 45, 0xF7]], "Scan 40 + 5 for C4 on step 1")
        self.assertEqual(self.hit()["scan"], 45)
        self.assertEqual(self.track_patch(), [40, 0, 90], "the lane's base Scan is untouched")

        # SEL clears the lock (no Go CR while a lock is shown), the note stays.
        since = len(c.fm1_out)
        c.fm1_tap("SEL")
        c.pump(200)
        self.assertEqual(self.sent(85, since), [CB + [85, 2, 0, C4, 0xF7]])
        self.assertEqual(self.sent(91, since), [])
        self.assertNotIn("scan", self.hit())
        self.assertEqual(self.hit()["pitch"], C4)

        # K2 still edits the held note's velocity, not its Scan.
        since = len(c.fm1_out)
        c.fm1_turn("K2", 5)
        c.pump(200)
        self.assertEqual(self.sent(85, since), [])
        self.assertEqual(self.hit()["velocity"], 101)
        self.assertNotIn("scan", self.hit())
        c.rhythm_pad(C4_PAD, 0)
        c.pump(200)

        # With nothing held, K3 locks nothing.
        since = len(c.fm1_out)
        c.fm1_turn("K3", 5)
        c.pump(200)
        self.assertEqual(self.sent(85, since), [])
        self.assertEqual(c.rhythm.pattern_writes, [])

    def track_patch(self):
        return json.loads(self.c.bridge_storage()[SLOTS])[2]["patch"]


if __name__ == "__main__":
    unittest.main()
