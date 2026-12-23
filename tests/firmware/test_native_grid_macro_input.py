"""Run panel input through the real simulator endpoint and pinned Thumb module."""
import importlib.util
import json
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import song_simulator as sim
from native_grid import IMAGE_SHA256


@unittest.skipUnless(importlib.util.find_spec("unicorn"), "Install Unicorn to run the Thumb guest")
class NativeGridMacroInput(unittest.TestCase):
    @contextmanager
    def panel(self, draft=None):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp, "00_Buddy", "Buddy Backbeat")
            original = sim.new_backbeat()
            sim.project_store.save(folder, original, sim.IDENTITY)

            def card_bytes():
                return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}

            before = card_bytes()
            with sim.server_for(temp, 0, native_grid=True) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    query = urlencode(dict(pack="00_Buddy", project="Buddy Backbeat"))
                    url = f"http://127.0.0.1:{server.server_port}/api/simulator/native-grid?{query}"

                    def post(command):
                        request = Request(url, headers={"Content-Type": "application/json"},
                                          data=json.dumps(command).encode())
                        try:
                            with urlopen(request, timeout=5) as result:
                                return result.status, json.load(result)
                        except HTTPError as error:
                            with error:
                                return error.code, json.load(error)

                    request = dict(kind="open", revision=1)
                    if draft is not None:
                        request["draft"] = draft
                    code, state = post(request)
                    self.assertEqual(code, 200, state)
                    self.assertEqual(state["image"], IMAGE_SHA256)
                    token = state["session"]

                    def command(**data):
                        return post(dict(data, session=token))

                    yield command
                    self.assertEqual(command(kind="close"), (200, {"closed": True}))
                    self.assertEqual(card_bytes(), before)
                    saved, revision, _ = sim.project_store.load(folder, sim.IDENTITY)
                    self.assertEqual((saved, revision), (original, 1))
                finally:
                    server.shutdown()
                    thread.join()

    def accepted(self, command, **data):
        status, state = command(**data)
        self.assertEqual(status, 200, state)
        return state

    def press(self, command, index):
        state = self.accepted(command, kind="panel", group=2, index=index, value=1)
        self.accepted(command, kind="panel", group=2, index=index, value=0)
        return state

    def start_delta(self, command, delta, running, page, pulse):
        state = self.accepted(command, kind="panel", group=5, index=1, value=delta)
        emitted = [word for word in state["midi"] if (word & 0xffff) == 0x6faf]
        self.assertEqual(emitted, [((64 + delta) << 16) | 0x6faf])
        self.assertEqual((state["running"], state["page"], state["pulse"]), (running, page, pulse))
        self.assertEqual(state["revision"], 1)
        self.assertFalse(state["exited"])
        self.assertEqual((state["notes"], state["edits"]), ([], []))

    def test_real_guest_reports_signed_start_in_confirmed_kick_and_wts(self):
        with self.panel() as command:
            self.press(command, 8)  # Sample, not Note/page selection.
            for slot, notice in ((0, 0x0177af), (1, 0x0977af)):
                with self.subTest(slot=slot):
                    self.assertIn(notice, self.press(command, slot)["midi"])
                    idle = self.accepted(command, kind="frame")
                    self.assertFalse(idle["running"])
                    for delta in (-16, -1, 1, 16):
                        with self.subTest(delta=delta):
                            self.start_delta(command, delta, False, idle["page"], idle["pulse"])

            running = self.accepted(command, kind="start")
            self.assertTrue(running["running"])
            self.start_delta(command, -1, True, running["page"], running["pulse"])
            self.assertFalse(self.accepted(command, kind="stop")["running"])

    def test_actual_patterns_follow_led_and_page_pin(self):
        with self.panel() as command:
            def state(**data):
                return self.accepted(command,**data)
            def check(reply,follow,page,led=None):
                self.assertEqual((reply["viewFollow"],reply["viewPage"]),(follow,page))
                if led is not None:
                    self.assertEqual(reply["patternsLed"],led)
            check(state(kind="frame"),True,0,[170,140])
            state(kind="start")
            check(state(kind="step",step=8),True,1,[170,140])
            check(self.press(command,0),False,0,[8,8])
            check(state(kind="step",step=9),False,0,[8,8])
            check(state(kind="panel",group=2,index=13,value=1),False,0,[8,8])
            check(state(kind="panel",group=2,index=13,value=0),True,1,[170,140])
            state(kind="step",step=1)
            check(self.press(command,1),False,1,[8,8])
            state(kind="panel",group=2,index=13,value=1)
            cue=state(kind="panel",group=1,index=1,value=446)
            self.assertEqual(cue["cue"]["pending"],"Fill")
            check(cue,False,1,[220,220])
            state(kind="panel",group=1,index=1,value=0)
            check(state(kind="panel",group=2,index=13,value=0),False,1,[220,220])
            check(state(kind="step",step=2),False,1,[0,0])
            state(kind="step",step=15)
            landed=state(kind="step",step=0)
            check(landed,False,1,[8,8])
            self.assertEqual(landed["cue"],{"live":"Fill","pending":None})
            state(kind="panel",group=2,index=13,value=1)
            followed=state(kind="panel",group=2,index=13,value=0)
            check(followed,True,0,[170,140])
            self.assertEqual(followed["cue"],{"live":"Fill","pending":None})
            stopped=state(kind="stop")
            self.assertEqual(stopped["cue"]["pending"],None)
            self.assertTrue(stopped["viewFollow"])
            self.assertEqual(stopped["patternsLed"],[170,140])

    def test_real_kit_drive_and_cutoff_detents_are_contextual(self):
        with self.panel() as command:
            for index in (4,6):
                self.assertEqual(command(kind="panel",group=5,index=index,value=1)[0],400)
            self.press(command,8)
            self.press(command,0)
            self.assertIn(0x0172af,self.accepted(command,kind="panel",group=1,index=20,value=446)["midi"])
            for index,control,delta in ((4,84,16),(6,86,-16)):
                state=self.accepted(command,kind="panel",group=5,index=index,value=delta)
                self.assertEqual([w for w in state["midi"] if w&0xffff==(control<<8)|0xaf],
                                 [((64+delta)<<16)|(control<<8)|0xaf])
                self.assertEqual(state["edits"],[])
                self.assertEqual(command(kind="panel",group=5,index=index,value=17)[0],400)
            self.accepted(command,kind="panel",group=1,index=20,value=0)
            self.assertIn(0x4154af,self.accepted(command,kind="panel",group=5,index=4,value=1)["midi"])
            self.press(command,1)
            self.assertEqual(command(kind="panel",group=5,index=6,value=-1)[0],400)

    def test_mixer_opens_only_on_release_and_preserves_guest_selection(self):
        with self.panel() as command:
            def edge(value):
                return self.accepted(command, kind="panel", group=2, index=14, value=value)

            self.assertNotIn(0x015faf, edge(1)["midi"])
            self.assertEqual(edge(0)["midi"].count(0x015faf), 1)
            self.assertNotIn(0x015faf, edge(0)["midi"])
            self.assertEqual(command(kind="panel", group=2, index=14, value=2)[0], 400)
            self.press(command, 8)  # Sample
            state = self.press(command, 1)
            self.assertIn(0x0977af, state["midi"])
            self.assertFalse(state["exited"])
            self.assertFalse(state["running"])
            self.assertEqual((state["notes"], state["edits"]), ([], []))

    def test_mixer_note_chord_and_mixer_number_stay_independent_across_slots(self):
        with self.panel() as command:
            def edge(group, index, value):
                return self.accepted(command, kind="panel", group=group, index=index, value=value)

            def select_slot(index):
                self.press(command, 8)
                return self.press(command, index)

            # Drum slot 1: Mixer + Note is not a numbered-engine ARP chord, so Mixer
            # still fires its plain release notice.
            self.assertIn(0x0177af, select_slot(0)["midi"])
            edge(2, 14, 1)
            self.assertFalse(any((w & 0xffff) == 0x5caf for w in edge(2, 9, 1)["midi"]))
            edge(2, 9, 0)
            self.assertIn(0x015faf, edge(2, 14, 0)["midi"])

            # Numbered slots 2..8 (WTS/Bass, empty rehearsal slots 3/4/6, Organ, Rings,
            # Buddy Play): Mixer + Note emits only 0x<slot>5caf and consumes Mixer.
            for index in range(1, 8):
                with self.subTest(slot=index + 1):
                    self.assertIn(0x77af | ((8 + index) << 16), select_slot(index)["midi"])
                    edge(2, 14, 1)
                    chord = edge(2, 9, 1)
                    self.assertEqual([w for w in chord["midi"] if (w & 0xffff) == 0x5caf],
                                     [(index << 16) | 0x5caf])
                    self.assertNotIn(0x015faf, edge(2, 9, 0)["midi"])
                    self.assertNotIn(0x015faf, edge(2, 14, 0)["midi"])

            # Reverse release order (Mixer up before Note up) also consumes the chord.
            self.assertIn(0x0977af, select_slot(1)["midi"])
            edge(2, 14, 1)
            self.assertIn(0x015caf, edge(2, 9, 1)["midi"])
            self.assertNotIn(0x015faf, edge(2, 14, 0)["midi"])
            self.assertFalse(any((w & 0xffff) in (0x5caf, 0x5faf) for w in edge(2, 9, 0)["midi"]))

            # Mixer + number updates slot colour without firing Mixer, Note, or slot switch.
            self.assertIn(0x0b77af, select_slot(3)["midi"])
            held = edge(2, 14, 1)
            before_rgb = held["pads"][3]
            coloured = edge(2, 3, 1)
            edge(2, 3, 0)
            self.assertNotEqual(coloured["pads"][3], before_rgb)
            self.assertIn(0x5eaf, [w & 0xffff for w in coloured["midi"]])
            self.assertFalse(any((w & 0xffff) in (0x5caf, 0x5faf, 0x77af) for w in coloured["midi"]))
            released = edge(2, 14, 0)
            self.assertNotIn(0x015faf, released["midi"])
            self.assertFalse(any((w & 0xffff) in (0x5caf, 0x77af) for w in released["midi"]))

            # Plain Mixer and plain Note remain independent after both chords.
            self.assertNotIn(0x015faf, edge(2, 14, 1)["midi"])
            self.assertIn(0x015faf, edge(2, 14, 0)["midi"])
            note_midi = self.press(command, 9)["midi"]
            self.assertFalse(any((w & 0xffff) in (0x5caf, 0x5faf) for w in note_midi))

    def test_length_detent_extends_only_the_held_pitch_in_a_shared_column(self):
        with self.panel() as command:
            def edge(group, index, value):
                return self.accepted(command, kind="panel", group=group, index=index, value=value)

            edge(2, 8, 1)  # Sample + Track 2 opens the guest WTS roll.
            self.assertIn(0x0977af, edge(2, 1, 1)["midi"])
            edge(2, 1, 0)
            edge(2, 8, 0)
            for pad, pitch in ((24, 60), (8, 62)):
                edge(1, pad, 448)
                self.assertIn(0xab | (pitch << 8) | (1 << 16), edge(1, pad, 0)["midi"])
            before = self.accepted(command, kind="frame")
            self.assertEqual(before["pads"][8], before["pads"][24])
            self.assertNotEqual(before["pads"][8], before["pads"][9])
            self.assertEqual(before["pads"][9], before["pads"][25])

            edge(1, 8, 448)  # Hold D4 only; C4 is on the same step.
            longer = edge(5, 3, 16)  # Physical Length is zero-based macro index 3.
            self.assertEqual([n for n in longer["midi"] if n & 255 in (0xaa, 0xa8)],
                             [0x013eaa, 0x503ea8])
            edge(1, 8, 0)
            after = self.accepted(command, kind="frame")
            self.assertNotEqual(after["pads"][9], before["pads"][9])
            self.assertEqual(after["pads"][24:26], before["pads"][24:26])
            self.assertEqual((after["running"], after["page"], after["revision"]),
                             (before["running"], before["page"], before["revision"]))
            self.assertFalse(any(n & 255 in (0xaa, 0xa8) for n in edge(5, 3, -16)["midi"]))

    def test_pitch_then_velocity_targets_only_the_held_wts_note(self):
        with self.panel() as command:
            def edge(group, index, value):
                return self.accepted(command, kind="panel", group=group, index=index, value=value)

            self.assertEqual(command(kind="panel", group=5, index=0, value=1)[0], 400)
            edge(2, 8, 1)
            self.assertIn(0x0977af, edge(2, 1, 1)["midi"])
            edge(2, 1, 0)
            edge(2, 8, 0)
            for pad in (24, 8):
                edge(1, pad, 448)
                edge(1, pad, 0)
            before = self.accepted(command, kind="frame")
            self.assertEqual(command(kind="panel", group=5, index=0, value=1)[0], 400)
            edge(1, 8, 448)
            moved = edge(5, 0, 1)
            self.assertEqual([n for n in moved["midi"] if n & 255 in (0xaa, 0xa6)],
                             [0x013eaa, 0x413ea6])
            self.assertEqual(moved["wtsHeldPads"], [8])
            louder = edge(5, 1, 16)
            self.assertEqual([n for n in louder["midi"] if n & 255 in (0xaa, 0xa7)],
                             [0x013faa, 0x503fa7])
            edge(1, 8, 0)
            after = self.accepted(command, kind="frame")
            self.assertEqual(after["wtsHeldPads"], [])
            self.assertNotEqual(after["pads"][0], before["pads"][0])
            self.assertNotEqual(after["pads"][8], before["pads"][8])
            self.assertEqual(after["pads"][24:26], before["pads"][24:26])
            self.assertEqual(command(kind="panel", group=5, index=0, value=-1)[0], 400)
            edge(1, 0, 448)
            self.assertEqual(edge(1, 24, 448)["wtsHeldPads"], [])
            self.assertEqual(command(kind="panel", group=5, index=0, value=-1)[0], 400)
            edge(1, 24, 0)
            edge(1, 0, 0)
            edge(2, 8, 1)
            edge(2, 8, 0)
            edge(1, 8, 448)
            self.assertEqual(command(kind="panel", group=5, index=0, value=-1)[0], 400)
            edge(1, 8, 0)

    def test_section_cue_reports_real_guest_state_without_writing_project(self):
        with self.panel() as command:
            def edge(group, index, value):
                return self.accepted(command, kind="panel", group=group, index=index, value=value)

            def cue(pad):
                edge(2, 13, 1)
                state = edge(1, pad, 448)
                edge(1, pad, 0)
                edge(2, 13, 0)
                return state

            start = self.accepted(command, kind="start")
            self.assertEqual(start["cue"], {"live": "Verse", "pending": None})
            self.accepted(command, kind="step", step=0)
            queued = cue(1)
            self.assertIn(0x0278af, queued["midi"])
            self.assertEqual(queued["cue"], {"live": "Verse", "pending": "Fill"})
            self.assertGreater(queued["pads"][1][1], queued["pads"][1][0])
            self.assertEqual(cue(1)["cue"], {"live": "Verse", "pending": None})
            queued = cue(1)
            self.assertEqual(queued["cue"], {"live": "Verse", "pending": "Fill"})
            end = self.accepted(command, kind="step", step=15)
            self.assertEqual(end["cue"], queued["cue"])
            landed = self.accepted(command, kind="step", step=0)
            self.assertEqual(landed["cue"], {"live": "Fill", "pending": None})
            # A stopped guest keeps the confirmed live section, but drops its queue.
            self.assertEqual(cue(0)["cue"], {"live": "Fill", "pending": "Verse"})
            stopped = self.accepted(command, kind="stop")
            self.assertEqual(stopped["cue"], {"live": "Fill", "pending": None})
            self.assertNotIn(0x0178af, cue(0)["midi"])
            self.assertEqual(self.press(command, 13)["cue"], stopped["cue"])

    def test_marked_wts_mailbox_write_is_not_a_drum_edit(self):
        with self.panel() as command:
            edits = []
            def edge(group, index, value):
                state = self.accepted(command, kind="panel", group=group, index=index, value=value)
                edits.extend(state["edits"])
                return state

            edge(2,8,1)
            self.assertIn(0x0977af,edge(2,1,1)["midi"])
            edge(2,1,0)
            edge(2,8,0)
            edge(1,24,448)
            self.assertIn(0x013cab,edge(1,24,0)["midi"])
            for _ in range(32):
                state = self.accepted(command,kind="frame")
                edits.extend(state["edits"])
            self.assertNotEqual(state["pads"][24], state["pads"][25])
            self.assertEqual(edits, [], "WTS storage must not become a physical Track 7 drum step")

    def test_unmarked_track_seven_drum_step_still_reports_mailbox_edit(self):
        with self.panel() as command:
            edits = []
            def edge(group, index, value):
                state = self.accepted(command, kind="panel", group=group, index=index, value=value)
                edits.extend(state["edits"])
                return state

            edge(2,9,1)
            edge(2,9,0)
            edge(2,19,1)
            edge(2,19,0)
            self.assertIn([6,60,96],edge(1,16,448)["notes"])
            edge(1,16,0)
            for _ in range(32):
                edits.extend(self.accepted(command,kind="frame")["edits"])
            self.assertEqual(edits, [[6,0,True,96]])

    def test_disposable_draft_restores_real_wts_chord_and_gate_without_card_write(self):
        draft = {"length":16, "bpm":120, "rows":[[0]*16 for _ in range(8)],
                 "wts":[[0,60,96,5],[0,63,112,21]]}
        draft["rows"][0][2]=87
        with self.panel(draft) as command:
            def edge(group,index,value):
                return self.accepted(command,kind="panel",group=group,index=index,value=value)
            drum=self.accepted(command,kind="frame")
            self.assertNotEqual(drum["pads"][2],drum["pads"][1])
            # The real SDK restart checks the seeded mutable image's CRC.
            resumed=self.accepted(command,kind="sdk",data=[240,0,32,41,0,96,5,247])
            self.assertEqual(resumed["restarts"],1)
            edge(2,8,1)
            self.assertIn(0x0977af,edge(2,1,1)["midi"])
            edge(2,1,0)
            edge(2,8,0)
            for _ in range(32):
                state=self.accepted(command,kind="frame")
                self.assertEqual(state["edits"],[])
            self.assertNotEqual(state["pads"][24],state["pads"][25])  # C4 onset
            self.assertNotEqual(state["pads"][1],state["pads"][25])  # D♯4 has an extended gate
            edge(1,0,448)
            changed=edge(5,3,-16)
            self.assertEqual([n for n in changed["midi"] if n&255 in (0xaa,0xa8)],
                             [0x013faa,0x303fa8])
            edge(1,0,0)
            after=self.accepted(command,kind="frame")
            self.assertEqual(after["pads"][1],after["pads"][25])

    def test_disposable_draft_rejects_conflicts_and_invalid_note_data(self):
        with self.panel() as command:
            rows=[[0]*16 for _ in range(8)]
            valid={"length":16,"bpm":120,"rows":rows,"wts":[[0,60,96,5]]}
            conflict={"length":16,"bpm":120,"rows":[row[:] for row in rows],"wts":[[0,60,96,5]]}
            conflict["rows"][6][0]=90
            for bad in (conflict,dict(valid,wts=[[0,60,96,0]]),
                        dict(valid,wts=[[0,60,96,5],[0,60,96,5]]),
                        dict(valid,rows=[[0]*16]*7),
                        dict(valid,bpm=0)):
                self.assertEqual(command(kind="open",revision=1,draft=bad)[0],400)
            self.assertEqual(command(kind="open",revision=2,draft=valid)[0],409)

    def test_rejects_invalid_detents_and_unsupported_macros(self):
        with self.panel() as command:
            for group, index, value in (
                (5, 3, 0), (5, 3, -17), (5, 3, 17), (5, 3, True),
                (5, 1, 0), (5, 1, -17), (5, 1, 17), (5, 1, 65535), (5, 1, 2**40),
                (5, 1, True), (5, 1, False), (5, 1, "1"), (5, 1, 1.0), (5, 1, None),
                (5, True, 1), (5, "1", 1), (5, 0, 1), (5, 2, -1), (5, 7, 1),
                (True, 1, 1), (4, 1, 1), (6, 1, 1),
                (1, 1, -1), (2, 1, -1), (2, 1, 2), (2, 10, 1),
            ):
                with self.subTest(group=group, index=index, value=value):
                    code, state = command(kind="panel", group=group, index=index, value=value)
                    self.assertEqual(code, 400, state)
                    self.assertIn(state["error"], ("Unknown panel input", "Expected integer panel input"))
            self.assertEqual(command(kind="panel", group=5, index=1)[0], 400)
            self.assertEqual(command(kind="macro", group=5, index=1, value=1)[0], 400)
            self.assertFalse(self.accepted(command, kind="panel", group=1, index=0, value=0)["running"])
            self.press(command, 8)
            self.assertIn(0x0177af, self.press(command, 0)["midi"])
