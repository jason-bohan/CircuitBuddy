"""Replay the native picker beacon, file service and FM-1 physical input path."""
import re
import struct
import unittest
from pathlib import Path

from test_chord_engine import run
from test_direct_rhythm import HOST, PREFIX, frame, listing

ROOT = Path(__file__).resolve().parents[2]


def blunt_module(abi=3, patterns=None):
    """Load the compiled 08blunt.mod in an ARM emulator: (call, entries, messages).
    With abi 4, call.service() answers its pattern reads from patterns: eight lists
    of 32 step-on flags, as host 7474 would (tools/native_grid.py)."""
    try:
        from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
    except ModuleNotFoundError as exc:
        if exc.name == "unicorn":
            raise unittest.SkipTest("Compiled Rhythm module needs Unicorn") from exc
        raise
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_SP, UC_ARM_REG_LR
    image = (ROOT / "rhythm-companion/blunt/08blunt.mod").read_bytes()
    magic, size, _, init, tick, event = struct.unpack_from("<4s5I", image)
    assert magic in (b"CRM1", b"CRM2") and size == len(image)
    clock = struct.unpack_from("<I", image, 24)[0] if magic == b"CRM2" else 0
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0, 0x10000)
    cpu.mem_map(0x0806a000, 0x2000)
    cpu.mem_write(0x400, image)
    address = 0x0806b000
    cpu.mem_write(0x0806a570, struct.pack("<8I", 0x31485243, abi, 0, 0, 0, 0, 0, address+1))
    cpu.mem_write(address, bytes.fromhex("7047"))
    messages = []
    refused = []
    attempts = []

    def send(c, *args):
        word = c.reg_read(UC_ARM_REG_R0)
        attempts.append(word)
        if refused and word == refused[0]:
            refused.pop(0)
            c.reg_write(UC_ARM_REG_R0, 0)
        else:
            messages.append(word)
            c.reg_write(UC_ARM_REG_R0, 1)

    cpu.hook_add(UC_HOOK_CODE, send, begin=address, end=address)
    def call(entry, *args):
        cpu.reg_write(UC_ARM_REG_SP, 0xf000)
        cpu.reg_write(UC_ARM_REG_LR, 0x9001)
        for reg, val in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), (0x8000, *args)):
            cpu.reg_write(reg, val)
        cpu.emu_start(0x400+entry, 0x9000, count=50000)
        return cpu.reg_read(UC_ARM_REG_R0)

    def service(ok=True):
        """Answer or refuse a posted read; returns the tracks it asked for."""
        word, = struct.unpack("<I", cpu.mem_read(0x3f4, 4))
        if word >> 24 != 0x50:
            return []
        q = 0x400 + size
        op, count, seq = cpu.mem_read(q+4, 3)
        assert op == 1 and seq == (word >> 16) & 255 and 1 <= count <= 4  # reads only, never writes
        tracks = []
        for i in range(count):
            e = q + 16 + i*328
            track = cpu.mem_read(e, 1)[0]
            tracks.append(track)
            row = b"".join(bytes([72, 1, 100, 7, 0]) if on else bytes(5) for on in patterns[track])
            if ok:
                cpu.mem_write(e+4, struct.pack("<HH", 31, 31))
                cpu.mem_write(e+8, row*2)
        cpu.mem_write(0x3f4, struct.pack("<I", 0x44000000 | seq << 16 | (1 if ok else 2)))
        return tracks

    call.refused = refused
    call.attempts = attempts
    call.service = service
    call.mailbox = lambda: struct.unpack("<I", cpu.mem_read(0x3f4, 4))[0]
    call.clock = clock
    call.led = lambda i: cpu.mem_read(0x8000+i, 1)[0]
    return call, (init, tick, event), messages


def announcement(lanes=(6,)):
    call, (init, tick, event), messages = blunt_module()
    call(init)
    call(tick, 0)
    assert not messages
    call(event, 2, lanes[0]-1, 1)
    for lane in lanes[1:]:  # each top-row tap adds a track: the Rhythm never passes Shift
        call(event, 1, lane-1, 256|100)
        call(event, 1, lane-1, 0)
    call(tick, 1)
    call(tick, 8)
    call(event, 2, 26, 1)
    assert call(tick, 9) == 0
    mask = sum(1 << (lane-1) for lane in lanes)
    expected = (0x507eab + (lanes[0]<<16) if len(lanes)==1 else
                0xab | ((124+(mask>>7))<<8) | ((mask&127)<<16))
    assert messages == [expected, expected, 0x507eab]
    return ["usbh pkt " + (m*256 + 10).to_bytes(4, "little").hex() for m in messages]


def open_blunt(beacon, name, channels=(0, 1, 2, 3, 4, 10, 6, 7)):
    # Track 6 is deliberately remapped from channel 6 to channel 11.
    return (HOST + [beacon, "wait 35", "turn PRESET 1", "wait 50", "expect cb_page 18"] +
            frame(PREFIX[:6] + [9, *channels, *([0]*10), 1]) + listing(5, 80, name))


class NativeBlunt(unittest.TestCase):
    def test_compiled_module_drives_preset_and_notes_without_bridge(self):
        beacon, _, close = announcement()
        out, _, midi = run(open_blunt(beacon, "80_Blunt.WAV") +
                          ["key 7 down", "wait 120", close, "wait 60", "key 7 up"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertRegex(midi.upper(), r"BA 08 50")
        self.assertRegex(midi.upper(), r"9A 3C [0-7][0-9A-F]")
        self.assertRegex(midi.upper(), r"8A 3C 00")
        self.assertNotRegex(midi.upper(), r"9E 3C")

    def test_choosing_tracks_finds_the_presets_without_a_presets_turn(self):
        # Jason's bench, 2026-12-22: open Blunt, press Note and play over the beat.
        beacon = "usbh pkt 0aab7e56"
        script = (HOST + [beacon, "wait 35", "expect cb_page 18", "wait 50"] +
                  frame(PREFIX[:6] + [9, 0, 1, 2, 3, 4, 10, 6, 7, *([0]*10), 1]) +
                  listing(5, 80, "80_Blunt.WAV") + ["wait 60", beacon, "key 7 down", "wait 120", "key 7 up", "wait 60"])
        out, _, midi = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertRegex(midi.upper(), r"BA 08 50")
        self.assertRegex(midi.upper(), r"9A 3C [0-7][0-9A-F]")

    def test_new_tracks_in_the_same_pack_reuse_the_listing(self):
        # A file session can stop the Rhythm's transport (Jason's bench, 2026-12-22), so the
        # pack is listed once: choosing other tracks only checks channels (SysEx 49).
        settings = frame(PREFIX[:6] + [9, 0, 1, 2, 3, 4, 10, 6, 7, *([0]*10), 1])
        first, second = "usbh pkt 0aab7e56", "usbh pkt 0aab7e57"
        script = (HOST + [first, "wait 85"] + settings + listing(5, 80, "80_Blunt.WAV") +
                  ["wait 60", "mark", second, "wait 60"] + settings + ["wait 60", second, "key 7 down", "wait 60"])
        out, _, midi = run([x for x in script if x != "mark"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        lines = midi.upper().splitlines()
        opens = [i for i, x in enumerate(lines) if "03 40 F7" in x]
        self.assertEqual(len(opens), 1)                      # one file session in all
        after = "\n".join(lines[opens[0]:])
        self.assertRegex(after, r"B6 08 50")                 # track 7 gets the sample
        self.assertRegex(after, r"96 3C [0-7][0-9A-F]")

    def test_closing_the_picker_does_not_start_a_find(self):
        out, _, midi = run(HOST + ["usbh pkt 0aab7e50", "wait 60", "key 7 down", "wait 60"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertNotRegex(midi.upper(), r"(BA 08|9A 3C)")

    def test_other_pack_cannot_select_or_play_an_unrelated_sample(self):
        out, _, midi = run(open_blunt("usbh pkt 0aab7e56", "80_Organ.wav") +
                          ["key 7 down", "wait 90", "key 7 up"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertNotRegex(midi.upper(), r"(BA 08|9A 3C)")

    def test_missing_heartbeat_releases_held_key(self):
        out, _, midi = run(open_blunt("usbh pkt 0aab7e56", "Blunt.wav") +
                          ["key 7 down", "wait 2200", "key 8 down", "wait 100"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertRegex(midi.upper(), r"8A 3C 00")
        self.assertNotRegex(midi.upper(), r"9A 3D")

    def test_duplicate_blunt_names_refuse_to_reassign_the_track(self):
        script = open_blunt("usbh pkt 0aab7e56", "Blunt.wav")
        script = script[:-len(listing(5, 80, "Blunt.wav"))]
        script += frame(PREFIX + [4]) + frame(PREFIX + [11, 5, 1, 2, 0])
        for slot in (80, 81):
            script += frame(PREFIX + [12, 5, 1, slot, *b"Blunt.wav"])
        out, _, midi = run(script + ["key 7 down", "wait 80"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertNotRegex(midi.upper(), r"(BA 08|9A 3C)")

    def test_selection_releases_previous_note_and_home_releases_last_note(self):
        out, _, midi = run(open_blunt("usbh pkt 0aab7e56", "Blunt.wav") +
                          ["key 7 down", "wait 70", "key 9 down", "wait 70",
                           "key 7 up", "wait 40", "tap HOME", "wait 80", "key 9 up"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        events = [x for x in midi.upper().splitlines() if "9A " in x or "8A " in x]
        for line, expected in zip(events, ("9A 3C", "8A 3C", "9A 3E", "8A 3E"), strict=True):
            self.assertIn(expected, line)

    def test_chord_leaves_drums_alone_and_reuses_just_the_released_voice(self):
        beacon, heartbeat, close = announcement((4, 5, 6))
        out, _, midi = run(open_blunt(beacon, "80_Blunt.wav") +
            ["key 7 down", "key 11 down", "key 14 down", "wait 800", heartbeat,
             "wait 100", "key 11 up", "wait 100", "key 12 down",
             "wait 700", heartbeat, "tap OCT+", "wait 100", close, "wait 150"])
        self.assertEqual(out.returncode, 0, out.stdout+out.stderr)
        events = [(int(t), int(s,16), int(k,16), int(v,16)) for t,s,k,v in
                  re.findall(r"(\d+) ms: ([89B][0-9A-F]) ([0-9A-F]{2}) ([0-9A-F]{2}) -> USBH",midi,re.I)]
        for ch,pan in ((3,24),(4,104),(10,24)):
            # Sample setup (Blunt sustains, so Loop), the knob defaults (buddy-play-knobs.h:
            # Chorus spreads the voices), then Level fading in from silence: a looped take
            # starts mid-sustain.
            self.assertEqual([(k,v) for _,s,k,v in events if s==0xb0+ch][:12],
                             [(8,80),(12,2),(15,0),(16,0),(21,64),(25,0),(27,127),(28,0),
                              (30,pan),(31,0),(32,0),(29,0)])
        notes = [(s,k) for _,s,k,_ in events if s>>4 in (8,9)]
        self.assertEqual(notes, [(0x93,60),(0x94,64),(0x9a,67),(0x84,64),
                                 (0x94,65),(0x83,60),(0x84,65),(0x8a,67)])
        self.assertFalse(any(s&15 in (0,1) for _,s,_,_ in events))
        self.assertGreater(min(t for t,s,_,_ in events if s>>4==8) -
                           max(t for t,s,k,_ in events if s>>4==9 and k in (60,64,67)), 800)

    def test_second_mask_byte_and_timeout_release_the_whole_chord(self):
        beacon, _, _ = announcement((3,8))
        out, _, midi = run(open_blunt(beacon, "Blunt.wav") +
                           ["key 7 down","key 11 down","wait 1750","key 14 down","wait 50"])
        self.assertEqual(out.returncode,0,out.stdout+out.stderr)
        self.assertEqual(re.findall(r"ms: ([89][0-9A-F] [0-9A-F]{2})",midi),
                         ["92 3C","97 40","82 3C","87 40"])

    def test_conflicting_channel_on_any_selected_track_refuses_entire_group(self):
        beacon="usbh pkt 0aab7c38"
        out, _, midi=run(open_blunt(beacon,"Blunt.wav", (0,1,2,3,4,0,6,7)) +
                         ["key 7 down","wait 50"])
        self.assertEqual(out.returncode,0,out.stdout+out.stderr)
        self.assertNotRegex(midi,r"ms: (B. 08|9. 3C)")

    def test_group_change_releases_every_voice_before_a_new_preset_choice(self):
        out, _, midi = run(open_blunt("usbh pkt 0aab7c38","Blunt.wav") +
            ["key 7 down","key 11 down","key 14 down","wait 120",
             "usbh pkt 0aab7e53","wait 80","key 16 down","wait 60"])
        self.assertEqual(out.returncode,0,out.stdout+out.stderr)
        self.assertEqual(re.findall(r"ms: ([89][0-9A-F] [0-9A-F]{2})",midi),
                         ["93 3C","94 40","9A 43","83 3C","84 40","8A 43"])

    def test_channel_remap_during_name_lookup_cannot_arm_unvalidated_channels(self):
        names=listing(5,80,"Blunt.wav")
        script=open_blunt("usbh pkt 0aab7c38","Blunt.wav")[:-len(names)]
        script+=frame(PREFIX[:6]+[9,0,1,2,3,4,0,6,7,*([0]*10),1])
        out, _, midi=run(script+names+["key 7 down","wait 80"])
        self.assertEqual(out.returncode,0,out.stdout+out.stderr)
        self.assertNotRegex(midi,r"ms: (B. 08|9. 3C)")


def pack_listing(rows):
    script = frame(PREFIX + [4]) + frame(PREFIX + [11, 5, 1, len(rows), 0])
    for slot, name in rows:
        script += frame(PREFIX + [12, 5, 1, slot, *name.encode()])
    return script


class CategoryPack(unittest.TestCase):
    """A staged category pack (tools/stage_buddy_play.py): PRESETS steps through its Buddy names."""
    ROWS = [(3, "03_Ember Bass.wav"), (5, "05_GILT.WAV"), (7, "07_Kick.wav"), (9, "09_Slate 01.wav")]

    def open_pack(self, turns):
        script = open_blunt("usbh pkt 0aab7e56", "unused")
        script = script[:-len(listing(5, 80, "unused"))] + pack_listing(self.ROWS)
        for turn in turns:
            script += ["wait 60", f"turn PRESET {turn}", "wait 60"]
        out, _, midi = run(script + ["key 7 down", "wait 60", "key 7 up", "wait 40"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return re.findall(r"ms: BA 08 ([0-9A-F]{2})", midi, re.I)

    def test_first_turn_finds_the_pack_and_later_turns_step_and_wrap(self):
        self.assertEqual(self.open_pack([]), ["03"])
        self.assertEqual(self.open_pack([1]), ["03", "05"])
        self.assertEqual(self.open_pack([1, 1]), ["03", "05", "03"])
        self.assertEqual(self.open_pack([-1]), ["03", "05"])

    def test_names_follow_the_play_catalog_aliases(self):
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        from play_presets import ALIASES
        header = (ROOT / "firmware/buddy-play-names.h").read_text()
        self.assertEqual(re.findall(r'"([^"]+)"', header), list(ALIASES.values()))
        # A wide preset's right side is "<name> R.wav": no name may already end that way.
        self.assertFalse([n for n in ALIASES.values() if n.endswith(" R")])


def cc_events(midi):
    return [(int(t), int(s, 16), int(k, 16), int(v, 16)) for t, s, k, v in
            re.findall(r"(\d+) ms: (B[0-9A-F]) ([0-9A-F]{2}) ([0-9A-F]{2}) -> USBH", midi, re.I)]


def note_events(midi):
    return [(int(t), int(s, 16), int(k, 16)) for t, s, k in
            re.findall(r"(\d+) ms: ([89][0-9A-F]) ([0-9A-F]{2}) [0-9A-F]{2} -> USBH", midi, re.I)]


class BuddyPlayKnobs(unittest.TestCase):
    """The simulator's Buddy Play controls on the FM-1 (firmware/buddy-play-knobs.h)."""

    def play(self, steps, lanes=(4, 5, 6)):
        beacon, heartbeat, _ = announcement(lanes)
        # The Blunt module repeats its beacon; without it the FM-1 drops the tracks after 1.5 s.
        script = []
        for step in steps:
            if step.startswith("wait "):
                for _ in range(int(step[5:]) // 400):
                    script += ["wait 400", heartbeat]
                step = f"wait {int(step[5:]) % 400}"
            script += [step, heartbeat]
        out, _, midi = run(open_blunt(beacon, "80_Blunt.wav") + ["wait 60"] + script + ["wait 60"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return midi

    def test_cutoff_and_resonance_reach_every_chosen_track_and_no_drum_track(self):
        midi = self.play(["turn K1 -27 5", "turn K2 40 5", "wait 60"])
        ccs = cc_events(midi)
        for ch in (3, 4, 10):
            self.assertEqual([v for _, s, k, v in ccs if s == 0xb0 + ch and k == 27][-1], 100)
            self.assertEqual([v for _, s, k, v in ccs if s == 0xb0 + ch and k == 28][-1], 40)
        self.assertFalse(any(s & 15 in (0, 1) for _, s, _, _ in ccs))

    def test_select_turns_to_the_effects_page_for_reverb_delay_and_output(self):
        midi = self.play(["turn SELECT 2", "turn K1 30 5", "turn K2 20 5", "turn K4 -40 5", "wait 60"])
        ccs = cc_events(midi)
        last = lambda cc: [v for _, s, k, v in ccs if s == 0xb3 and k == cc][-1]
        self.assertEqual((last(31), last(32)), (30, 20))
        self.assertEqual([v for _, s, k, v in ccs if s == 0xb3 and k == 27], [127])
        # Output moves Level only once a note sounds.
        midi = self.play(["turn SELECT 2", "turn K4 -40 5", "key 7 down", "wait 60"])
        self.assertIn(60, [v for _, s, k, v in cc_events(midi) if s == 0xb3 and k == 29])

    def test_release_fades_level_before_the_note_off(self):
        midi = self.play(["turn SELECT 1", "turn K4 89 2", "key 7 down", "wait 200",
                          "key 7 up", "wait 1600"], lanes=(4,))
        notes = note_events(midi)
        self.assertEqual([(s, k) for _, s, k in notes], [(0x93, 60), (0x83, 60)])
        up = [t for t, s, _ in notes if s == 0x83][0] - [t for t, s, _ in notes if s == 0x93][0]
        self.assertGreater(up, 200 + 1000)
        wire = midi.splitlines()
        off_line = next(i for i, line in enumerate(wire) if "83 3C 00 -> USBH" in line)
        levels = [v for _, s, k, v in cc_events("\n".join(wire[:off_line])) if s == 0xb3 and k == 29]
        restored = [v for _, s, k, v in cc_events("\n".join(wire[off_line+1:])) if s == 0xb3 and k == 29]
        self.assertEqual(restored, [100])
        peak = levels.index(100)   # Blunt loops, so it fades in over 10 ms first
        self.assertEqual(levels[:peak + 1], sorted(levels[:peak + 1]))
        self.assertLess(levels[-1], 10)
        self.assertEqual(levels[peak:], sorted(levels[peak:], reverse=True))

    def test_attack_starts_silent_and_rises(self):
        midi = self.play(["turn SELECT 1", "turn K1 90 2", "key 7 down", "wait 1500"], lanes=(4,))
        levels = [v for _, s, k, v in cc_events(midi) if s == 0xb3 and k == 29]
        self.assertEqual(levels[0], 0)
        self.assertEqual(levels[-1], 100)
        self.assertEqual(levels, sorted(levels))

    def test_freeze_holds_the_chord_until_a_new_chord(self):
        pads = ["turn SELECT 4", "turn K4 1", "turn SELECT -3", "turn K4 -38 2"]  # Freeze on, Release 0
        midi = self.play(pads + ["key 7 down", "key 11 down", "wait 100", "key 7 up", "key 11 up",
                                 "wait 400", "key 14 down", "wait 100"])
        self.assertEqual([(s, k) for _, s, k in note_events(midi)],
                         [(0x93, 60), (0x94, 64), (0x83, 60), (0x84, 64), (0x93, 67)])

    def test_chorus_spreads_voices_and_cassette_drives_them(self):
        midi = self.play(["turn SELECT 4", "turn K1 1", "turn K2 1", "wait 60"])
        ccs = cc_events(midi)
        last = lambda ch, cc: [v for _, s, k, v in ccs if s == 0xb0 + ch and k == cc][-1]
        self.assertEqual([last(ch, 30) for ch in (3, 4, 10)], [24, 104, 24])
        self.assertEqual({last(ch, 25) for ch in (3, 4, 10)}, {64})

    def test_pitch_moves_in_semitone_steps(self):
        midi = self.play(["turn SELECT 3", "turn K1 63 2", "wait 60"])
        self.assertEqual([v for _, s, k, v in cc_events(midi) if s == 0xb3 and k == 21][-1], 66)


class BuddyPlayScreen(unittest.TestCase):
    """The LED field animates without repainting the bands around it (owner: redraw glitches)."""

    def test_animation_repaints_only_the_field(self):
        beacon, heartbeat, _ = announcement((4, 5, 6))
        steps = ["wait 200", heartbeat, "key 7 down", "key 11 down", "wait 300", heartbeat,
                 "expect panel_key_paints >-1"]
        for _ in range(4):
            steps += ["wait 300", heartbeat]
        steps += ["expect panel_key_paints >-1"]
        out, _, _ = run(open_blunt(beacon, "80_Blunt.wav") + steps)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        before, after = [int(v) for v in re.findall(r"^  ok panel_key_paints == (-?\d+)", out.stdout, re.M)]
        # 1.2 s of drift is about 15 field frames; the key row repaints only when the cue band changes.
        self.assertLessEqual(after - before, 2)


class BuddyPlayVoicing(unittest.TestCase):
    """Loop and mono per preset, from Play's own data (tools/play_presets.py VOICING)."""

    def play(self, name, keys, lanes=(4, 5, 6)):
        beacon, heartbeat, _ = announcement(lanes)
        script = open_blunt(beacon, name) + ["wait 60", heartbeat]
        script += [f"key {k} down" for k in keys] + ["wait 200", heartbeat]
        out, _, midi = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return midi

    def test_mono_preset_plays_one_voice_on_the_first_track(self):
        midi = self.play("80_Gilt.wav", (7, 11, 14))
        ons = [(s, k) for _, s, k in note_events(midi) if s >> 4 == 9]
        # Each new key retriggers the one voice on track 4; the other tracks stay silent.
        self.assertEqual({s for s, _ in ons}, {0x93})
        self.assertEqual(ons[-1], (0x93, 67))

    def test_non_sustaining_preset_stays_gated_and_poly(self):
        midi = self.play("80_Ember Bass.wav", (7, 11))
        ccs = cc_events(midi)
        self.assertEqual({v for _, s, k, v in ccs if k == 12 and s in (0xb3, 0xb4, 0xba)}, {1})
        self.assertEqual(len([1 for _, s, _ in note_events(midi) if s >> 4 == 9]), 2)

    def test_header_flags_follow_play_voicing(self):
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        from play_presets import ALIASES, VOICING, voicing_flags
        header = (ROOT / "firmware/buddy-play-names.h").read_text()
        flags = [int(v) for v in re.search(r"bp_flags\[BP_NAMES\]=\{([^}]*)\}", header)[1].replace("\n", "").split(",") if v.strip()]
        expected = []
        for name in ALIASES.values():
            loops, mono, _ = voicing_flags(*VOICING[name]) if name in VOICING else (False, False, 0)
            expected.append(int(loops) | int(mono) << 1)
        self.assertEqual(flags, expected)


# Bend page K3 turned right: Stereo Pairs on.
PAIRS_ON = ["spin SELECT 3", "wait 30", "turn K3 3", "wait 30"]


class BuddyPlayWide(unittest.TestCase):
    """A wide preset staged as a left/right pair (tools/stage_buddy_play.py, #637). By default
    each chosen track is a voice, the tracks taking the left and right takes in turn; with
    Stereo Pairs on each key plays on two tracks, the left take hard left, the right hard right."""

    def play(self, rows, keys, lanes=(3, 4, 5, 6), pairs=True):
        beacon, heartbeat, _ = announcement(lanes)
        script = open_blunt(beacon, "unused")
        script = script[:-len(listing(5, 80, "unused"))] + pack_listing(rows) + ["wait 60", heartbeat]
        if pairs:
            script += PAIRS_ON + [heartbeat]
        script += [f"key {k} down" for k in keys] + ["wait 200", heartbeat]
        script += [f"key {k} up" for k in keys] + ["wait 400", heartbeat, "wait 400", heartbeat]
        out, _, midi = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return cc_events(midi), note_events(midi)

    @staticmethod
    def last(ccs, ch, cc):
        values = [v for _, s, k, v in ccs if s == 0xb0 + ch and k == cc]
        return values[-1] if values else None

    def test_pairs_play_each_key_left_and_right(self):
        ccs, notes = self.play([(3, "03_Blunt.wav"), (4, "04_Blunt R.wav")], (7, 11))
        # Tracks 3+4 and 5+6 (channel 11) pair up; each pair's second track plays the right take.
        self.assertEqual([self.last(ccs, ch, 8) for ch in (2, 3, 4, 10)], [3, 4, 3, 4])
        self.assertEqual([self.last(ccs, ch, 30) for ch in (2, 3, 4, 10)], [0, 127, 0, 127])
        self.assertEqual({self.last(ccs, ch, 15) for ch in (2, 3, 4, 10)}, {0})   # no choke inside a pair
        ons = sorted((s, k) for _, s, k in notes if s >> 4 == 9)
        self.assertEqual(ons, [(0x92, 60), (0x93, 60), (0x94, 64), (0x9a, 64)])
        offs = sorted((s, k) for _, s, k in notes if s >> 4 == 8)
        self.assertEqual(offs, [(0x82, 60), (0x83, 60), (0x84, 64), (0x8a, 64)])
        # Both sides of a voice start together and carry the same Level.
        start = {s & 15: t for t, s, k in notes if s >> 4 == 9}
        self.assertEqual(start[2], start[3])
        self.assertEqual([v for _, s, k, v in ccs if s == 0xb2 and k == 29],
                         [v for _, s, k, v in ccs if s == 0xb3 and k == 29])

    def test_an_odd_last_track_rests(self):
        ccs, notes = self.play([(3, "03_Blunt.wav"), (4, "04_Blunt R.wav")], (7, 11), lanes=(3, 4, 5))
        # One pair is one voice: the second key moves it, as a single track would.
        ons = [(s, k) for _, s, k in notes if s >> 4 == 9]
        self.assertEqual({s & 15 for s, _ in ons}, {2, 3})
        self.assertEqual(sorted(ons[-2:]), [(0x92, 64), (0x93, 64)])
        self.assertEqual(self.last(ccs, 4, 30), 64)

    def test_by_default_every_track_is_a_voice_with_sides_in_turn(self):
        ccs, notes = self.play([(3, "03_Blunt.wav"), (4, "04_Blunt R.wav")], (7, 11, 14, 17), pairs=False)
        ons = sorted((s, k) for _, s, k in notes if s >> 4 == 9)
        self.assertEqual(ons, [(0x92, 60), (0x93, 64), (0x94, 67), (0x9a, 70)])
        # Tracks 3 and 5 play the left take left of centre; 4 and 6 the right take right of it.
        self.assertEqual([self.last(ccs, ch, 8) for ch in (2, 3, 4, 10)], [3, 4, 3, 4])
        self.assertEqual([self.last(ccs, ch, 30) for ch in (2, 3, 4, 10)], [24, 104, 24, 104])

    def test_mono_wide_preset_plays_one_pair_even_with_pairs_off(self):
        ccs, notes = self.play([(3, "03_Gilt.wav"), (4, "04_Gilt R.wav")], (7, 11, 14), pairs=False)
        self.assertEqual({s & 15 for _, s, _ in notes if s >> 4 == 9}, {2, 3})
        self.assertEqual([self.last(ccs, ch, 30) for ch in (2, 3)], [0, 127])

    def test_one_track_plays_the_left_take_centred(self):
        ccs, notes = self.play([(3, "03_Blunt.wav"), (4, "04_Blunt R.wav")], (7,), lanes=(4,))
        self.assertEqual((self.last(ccs, 3, 8), self.last(ccs, 3, 30)), (3, 64))
        self.assertEqual([(s, k) for _, s, k in notes if s >> 4 == 9], [(0x93, 60)])

    def test_a_mono_preset_alone_stays_centred_with_chorus_on(self):
        ccs, notes = self.play([(3, "03_Gilt.wav")], (7,), lanes=(3, 4, 5))
        self.assertEqual(self.last(ccs, 2, 30), 64)
        self.assertEqual([(s, k) for _, s, k in notes if s >> 4 == 9], [(0x92, 60)])

    def test_a_right_take_alone_is_not_a_preset(self):
        ccs, notes = self.play([(4, "04_Blunt R.wav")], (7,))
        self.assertEqual(notes, [])
        self.assertIsNone(self.last(ccs, 2, 8))


class BuddyPlayZones(unittest.TestCase):
    """Low, middle and high C takes (tools/stage_buddy_play.py, #635): each key plays the
    nearest one, sent so it sounds at the key's pitch."""
    ROWS = [(3, "03_Ember Bass.wav"), (4, "04_Ember Bass lo.wav"), (5, "05_Ember Bass hi.wav")]

    def play(self, steps, rows=ROWS, lanes=(4,)):
        beacon, heartbeat, _ = announcement(lanes)
        script = open_blunt(beacon, "unused")
        script = script[:-len(listing(5, 80, "unused"))] + pack_listing(rows) + ["wait 60", heartbeat]
        for step in steps:
            script += [step, "wait 30", heartbeat]
        out, _, midi = run(script + ["wait 400", heartbeat])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        # (kind, value) on track 4's channel: ("slot", n) for CC 8, ("on"/"off", note).
        events = re.findall(r"ms: (B3 08|93|83) ([0-9A-F]{2})", midi, re.I)
        return [({"B3 08": "slot", "93": "on", "83": "off"}[k.upper()], int(v, 16)) for k, v in events]

    def test_each_key_takes_the_nearest_root_before_its_note_on(self):
        events = self.play(["key 7 down", "key 7 up", "wait 300",       # C4: middle C as prepared
                            "tap OCT+", "tap OCT+", "key 7 down", "key 7 up", "wait 300",   # C6
                            "tap OCT-", "tap OCT-", "tap OCT-", "tap OCT-", "key 7 down", "key 7 up"])  # C2
        self.assertEqual(events, [("slot", 3), ("on", 60), ("off", 60),
                                  ("slot", 5), ("on", 60), ("off", 60),
                                  ("slot", 4), ("on", 60), ("off", 60)])

    def test_between_roots_the_note_is_sent_relative_to_the_take(self):
        # G5 (79) is nearer high C (84): the high take, sent 5 below middle C.
        events = self.play(["tap OCT+", "key 14 down", "key 14 up", "wait 300",
                            "key 0 down", "key 0 up"])           # F4 (65): middle C's take
        self.assertEqual(events, [("slot", 3), ("slot", 5), ("on", 55), ("off", 55),
                                  ("slot", 3), ("on", 65), ("off", 65)])

    def test_without_zones_every_key_plays_middle_c(self):
        events = self.play(["tap OCT+", "tap OCT+", "key 7 down", "key 7 up"], rows=self.ROWS[:1])
        self.assertEqual(events, [("slot", 3), ("on", 84), ("off", 84)])

    def test_a_wide_pair_takes_each_side_of_the_zone(self):
        rows = [(3, "03_Blunt.wav"), (4, "04_Blunt R.wav"), (5, "05_Blunt hi.wav"), (6, "06_Blunt hi R.wav")]
        beacon, heartbeat, _ = announcement((3, 4))
        script = open_blunt(beacon, "unused")
        script = script[:-len(listing(5, 80, "unused"))] + pack_listing(rows) + ["wait 60", heartbeat]
        script += PAIRS_ON + [heartbeat]
        script += ["tap OCT+", "tap OCT+", "wait 30", heartbeat, "key 7 down", "wait 60", heartbeat]
        out, _, midi = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        slots = {ch: [int(v, 16) for v in re.findall(rf"ms: B{ch} 08 ([0-9A-F]{{2}})", midi, re.I)] for ch in "23"}
        self.assertEqual(slots, {"2": [3, 5], "3": [4, 6]})
        self.assertEqual(sorted(re.findall(r"ms: (9[23] 3C)", midi)), ["92 3C", "93 3C"])

    def test_soft_keys_take_the_soft_layer_and_loud_keys_alternate_round_robins(self):
        # #639: a mono preset's soft layer and second round robin at middle C.
        rows = [(3, "03_Ember Bass.wav"), (4, "04_Ember Bass soft.wav"), (5, "05_Ember Bass rr.wav")]
        events = self.play(["key 7 down 30", "key 7 up", "wait 300",
                            "key 7 down 110", "key 7 up", "wait 300",
                            "key 7 down 110", "key 7 up", "wait 300",
                            "key 7 down 110", "key 7 up"], rows=rows)
        self.assertEqual([v for k, v in events if k == "slot"], [3, 4, 5, 3, 5])
        self.assertEqual([v for k, v in events if k == "on"], [60] * 4)

    def test_layers_stay_at_middle_c_and_need_their_takes(self):
        rows = self.ROWS + [(6, "06_Ember Bass soft.wav")]
        # High C keeps its own take at any velocity; without an rr take loud keys repeat middle C.
        events = self.play(["tap OCT+", "tap OCT+", "key 7 down 30", "key 7 up", "wait 300",
                            "tap OCT-", "tap OCT-", "key 7 down 110", "key 7 up", "wait 300",
                            "key 7 down 110", "key 7 up"], rows=rows)
        self.assertEqual([v for k, v in events if k == "slot"], [3, 5, 3])

    def test_zone_names_are_not_other_presets(self):
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        from play_presets import ALIASES
        names = {n.lower() for n in ALIASES.values()}
        for n in names:
            for sfx in (" lo", " hi", " r", " lo r", " hi r", " soft", " rr"):
                self.assertNotIn(n + sfx, names)


def pad_word(key, value):
    """A Blunt keyboard word (channel-6 poly pressure) as the FM-1's USB host receives it."""
    msg = 0xa5 | (key << 8) | (value << 16)
    return "usbh pkt " + (msg*256 + 10).to_bytes(4, "little").hex()


class SplitKeyboard(unittest.TestCase):
    """Rhythm pads and FM-1 keys as one keyboard for Buddy Play (#641)."""

    def keyboard(self, lanes=(4, 5, 6)):
        call, (init, tick, event), messages = blunt_module()
        call(init)
        call(event, 1, lanes[0]-1, 256|100)
        call(event, 1, lanes[0]-1, 0)
        for lane in lanes[1:]:
            call(event, 1, lane-1, 256|100)
            call(event, 1, lane-1, 0)
        call(tick, 1)
        messages.clear()
        call(event, 2, 9, 1)  # Note: the pads become the keyboard
        call(event, 2, 9, 0)
        return call, tick, event, messages

    def test_module_sends_buddy_grid_keyboard_words(self):
        call, tick, event, messages = self.keyboard()
        call(event, 1, 24, 256|200)   # lower white C: semitone 0, velocity 100
        call(event, 1, 17, 256|120)   # black key above it: semitone 1
        call(event, 1, 16, 256|120)   # a gap between black keys sends nothing
        call(event, 1, 24, 0)
        call(event, 1, 1, 256|80)     # top row plays the upper octave, not a track choice
        call(event, 2, 20, 1)         # Up: the FM-1 owns the octave
        call(event, 2, 19, 1)
        self.assertEqual(messages, [0xa5 | 24 << 8 | 100 << 16, 0xa5 | 25 << 8 | 60 << 16,
                                    0xa5 | 24 << 8, 0xa5 | 37 << 8 | 40 << 16,
                                    0xa5 | 127 << 8 | 65 << 16, 0xa5 | 127 << 8 | 63 << 16])
        messages.clear()
        call(tick, 8)  # the beacon still names the same three tracks
        self.assertEqual(messages, [0xab | 124 << 8 | 0x38 << 16])

    def test_shared_upper_c_and_leaving_the_keyboard_release_every_key(self):
        call, tick, event, messages = self.keyboard()
        call(event, 1, 8, 256|100)    # pads 8 and 31 are both the middle C
        call(event, 1, 31, 256|100)
        call(event, 1, 8, 0)
        self.assertEqual(messages, [0xa5 | 36 << 8 | 50 << 16])
        call(event, 1, 15, 256|100)   # top C, semitone 24
        call(event, 2, 9, 1)          # Note again: back to the track picker
        self.assertEqual(messages[1:], [0xa5 | 48 << 8 | 50 << 16, 0xa5 | 48 << 8, 0xa5 | 36 << 8])
        messages.clear()
        call(event, 1, 0, 256|100)    # the top row picks tracks again: track 1 joins 4-6
        call(tick, 1)
        self.assertEqual(messages, [0xab | 124 << 8 | 0x39 << 16])

    def release_rig(self):
        call, (init, tick, event), messages = blunt_module(4, [[False]*32 for _ in range(8)])
        call(init)
        for lane in (3, 4, 5):
            call(event, 1, lane, 256|100)
            call(event, 1, lane, 0)
        call(tick, 1)
        call.service()
        beacon = messages.pop()
        call(event, 2, 9, 1)
        call(event, 2, 9, 0)
        return call, tick, event, messages, beacon

    def test_refused_release_retries_on_pad_up_or_note_exit_and_keeps_fm1_voice(self):
        target = 0xa5 | 24 << 8
        for action in ("pad-up", "Note exit"):
            for refuse in (False, True):
                with self.subTest(action=action, refuse=refuse):
                    call, tick, event, messages, beacon = self.release_rig()
                    call(event, 1, 24, 256|200)
                    attack = messages.pop()
                    if refuse:
                        call.refused.append(target)
                    if action == "pad-up":
                        call(event, 1, 24, 0)
                    else:
                        call(event, 2, 9, 1)
                    for n in range(2, 33):
                        call.service()
                        self.assertEqual(call(tick, n), 1)
                    self.assertFalse(call.refused)
                    self.assertTrue(all(w in (target, beacon) for w in messages))
                    self.assertEqual(messages.count(target), 1)
                    self.assertEqual(call.attempts.count(target), 2 if refuse else 1)
                    self.assertIn(beacon, messages)

                    # Only words accepted by the actual module's sink reach the compiled FM-1.
                    def packet(word):
                        return "usbh pkt " + (word*256 + 10).to_bytes(4, "little").hex()

                    script = open_blunt(packet(beacon), "80_Blunt.wav") + [
                        "wait 60", packet(beacon), packet(attack), "wait 50", "key 7 down", "wait 50"
                    ]
                    for word in messages:
                        script += [packet(word), "wait 50"]
                    out, _, midi = run(script + ["wait 500", packet(beacon)])
                    self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                    events = note_events(midi)
                    self.assertEqual([(s,k) for _,s,k in events if s >> 4 == 9],
                                     [(0x93,29),(0x94,60)])
                    self.assertEqual([(s,k) for _,s,k in events if s >> 4 == 8], [(0x83,29)])

    def test_refused_release_of_shared_pitch_leaves_independent_fm1_key_held(self):
        call, tick, event, messages, beacon = self.release_rig()
        call(event, 1, 15, 256|200)  # Rhythm upper C is the FM-1's lowest key, pitch 53.
        attack = messages.pop()
        release = attack & 0xffff
        call.refused.append(release)
        call(event, 1, 15, 0)
        for n in range(2, 18):
            call.service()
            call(tick, n)
        self.assertEqual(messages.count(release), 1)

        def packet(word):
            return "usbh pkt " + (word*256 + 10).to_bytes(4, "little").hex()

        script = open_blunt(packet(beacon), "80_Blunt.wav") + [
            "wait 60", packet(beacon), "key 0 down", "wait 50", packet(attack), "wait 50"
        ]
        for word in messages:
            script += [packet(word), "wait 100"]
        script += ["wait 400", packet(beacon)]
        out, _, midi = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual([(s,k) for _,s,k in note_events(midi)], [(0x93,53)])
        out, _, midi = run(script + ["key 0 up", "wait 500", packet(beacon)])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual([(s,k) for _,s,k in note_events(midi)], [(0x93,53),(0x83,53)])

    def test_refused_release_repress_and_shared_c_do_not_send_a_stale_off(self):
        for first, second in ((24, 24), (8, 31), (31, 8)):
            with self.subTest(first=first, second=second):
                call, tick, event, messages, beacon = self.release_rig()
                attack = 0xa5 | (24 if first == 24 else 36) << 8 | 100 << 16
                release = attack & 0xffff
                call(event, 1, first, 256|200)
                call.refused.append(release)
                call(event, 1, first, 0)
                call(event, 1, second, 256|200)
                for n in range(2, 10):
                    call.service()
                    call(tick, n)
                self.assertEqual([w for w in messages if w != beacon], [attack])
                call(event, 1, second, 0)
                for n in range(10, 20):
                    call.service()
                    call(tick, n)
                self.assertEqual([w for w in messages if w != beacon], [attack, release])

    def test_persistent_release_refusal_retries_without_stalling_picker_or_projects_exit(self):
        call, tick, event, messages, beacon = self.release_rig()
        call(event, 1, 24, 256|200)
        target = 0xa5 | 24 << 8
        call.refused.extend([target]*100)
        call(event, 2, 9, 1)
        for n in range(2, 20):
            call.service()
            self.assertEqual(call(tick, n), 1)
        self.assertGreater(call.attempts.count(target), 1)
        self.assertNotIn(target, messages)
        self.assertIn(beacon, messages)
        call.refused.clear()
        call.service()
        call(tick, 20)
        self.assertEqual(messages.count(target), 1)
        # A rejected release during Projects exit must not strand the Rhythm in the module.
        call(event, 2, 9, 1)
        call(event, 1, 24, 256|200)
        call.refused.extend([target]*100)
        call(event, 2, 26, 1)
        for n in range(21, 25):
            call.service()
            if not call(tick, n):
                break
        else:
            self.fail("Projects exit hung while release was refused")
        self.assertEqual(messages[-1], 0x507eab)

    def test_note_chooses_tracks_three_to_eight_in_one_tap(self):
        call, (init, tick, event), messages = blunt_module()
        call(init)
        call(event, 2, 9, 1)          # Note, nothing chosen: six voices, drums on 1-2 untouched
        call(tick, 1)
        self.assertEqual(messages, [0xab | 125 << 8 | 0x7c << 16])
        messages.clear()
        call(event, 2, 9, 1)          # Note alone still opens the keyboard
        call(event, 1, 24, 256|100)
        self.assertEqual(messages, [0xa5 | 24 << 8 | 50 << 16])

    def test_six_tracks_from_the_shortcut_play_a_six_note_chord(self):
        call, (init, tick, event), messages = blunt_module()
        call(init)
        call(event, 2, 9, 1)
        call(tick, 1)
        beacon = "usbh pkt " + (messages[0]*256 + 10).to_bytes(4, "little").hex()
        script = open_blunt(beacon, "80_Blunt.wav") + ["wait 60", beacon]
        for k in (0, 4, 7, 11, 14, 17):
            script += [f"key {k} down", beacon]
        out, _, midi = run(script + ["wait 100", beacon])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        ons = [s for _, s, _ in note_events(midi) if s >> 4 == 9]
        # Tracks 3-8 on their channels (track 6 is remapped to channel 11 in open_blunt).
        self.assertEqual(sorted(ons), [0x92, 0x93, 0x94, 0x96, 0x97, 0x9a])

    def test_note_picks_the_tracks_with_empty_patterns_on_host_7474(self):
        # Tracks 1, 2 and 5 carry notes; 3, 4, 6, 7 and 8 are empty.
        patterns = [[s % 4 == 0 for s in range(32)] if t in (0, 1, 4) else [False]*32 for t in range(8)]
        call, (init, tick, event), messages = blunt_module(4, patterns)
        call(init)
        asked, frame = [], 0
        while frame < 200 and sorted(set(asked)) != list(range(8)):
            call(tick, frame)
            asked += call.service()
            frame += 1
        self.assertEqual(sorted(set(asked)), list(range(8)))
        call(tick, frame)
        call(event, 2, 9, 1)
        for n in range(frame+1, frame+20):
            call(tick, n)
            call.service()
        self.assertEqual(messages[-1], 0xab | 125 << 8 | 0x6c << 16)
        call(event, 2, 27, 1)         # the simulator still passes Shift: Shift + Note re-picks
        call(event, 2, 2, 1)          # track 3 out
        call(event, 2, 9, 1)
        for n in range(frame+20, frame+40):
            call(tick, n)
            call.service()
        self.assertEqual(messages[-1], 0xab | 125 << 8 | 0x6c << 16)


    def test_note_does_not_choose_occupied_tracks_when_all_are_busy(self):
        call, (init, tick, event), messages = blunt_module(4, [[True]*32 for _ in range(8)])
        call(init)
        for tick_no in range(20):
            call(tick, tick_no)
            call.service()
        call(event, 2, 9, 1)
        call(tick, 21)
        self.assertEqual(messages, [], "warm cached result cannot authorize a selection")
        call.service()
        for n in range(22, 40):
            call(tick, n)
            call.service()
        self.assertEqual(messages, [0xab | 126 << 8 | 80 << 16])
        call(event, 2, 3, 1)  # deliberately choose Track 4 instead
        call(tick, 40)
        self.assertEqual(messages[-1], 0xab | 126 << 8 | 84 << 16)

    def test_note_waits_for_both_pattern_banks_then_picks_only_free_tracks(self):
        patterns = [[t not in (2, 6)]*32 for t in range(8)]
        call, (init, tick, event), messages = blunt_module(4, patterns)
        call(init)
        call(event, 2, 9, 1)
        call(tick, 0)
        self.assertEqual(messages, [], "no selection before any bank is read")
        self.assertEqual(call.service(), list(range(4)))
        call(tick, 1)
        self.assertEqual(messages, [], "no selection after only one bank is read")
        for tick_no in range(2, 20):
            call(tick, tick_no)
            call.service()
        self.assertTrue(messages)
        self.assertTrue(all(m == (0xab | 124 << 8 | 0x44 << 16) for m in messages))


    def test_warm_note_picks_newly_free_lane_not_cached_empty_lane(self):
        patterns = [[t != 2]*32 for t in range(8)]
        call, (init, tick, event), messages = blunt_module(4, patterns)
        call(init)
        for n in range(20):
            call(tick, n)
            call.service()
        patterns[2][0] = True
        patterns[6] = [False]*32
        call(event, 2, 9, 1)
        call(tick, 20)
        self.assertEqual(messages, [])
        for n in range(21, 40):
            call.service()
            call(tick, n)
        self.assertTrue(messages)
        self.assertTrue(all(m == (0xab | 126 << 8 | 87 << 16) for m in messages))

    def test_warm_note_discards_a_read_started_before_the_gesture(self):
        patterns = [[t != 2]*32 for t in range(8)]
        call, (init, tick, event), messages = blunt_module(4, patterns)
        call(init)
        frame_no = 0
        for frame_no in range(20):
            call(tick, frame_no)
            call.service()
        # The next periodic bank sees Track 3 as empty. Its reply is waiting
        # in the mailbox when an edit fills Track 3 and Note is pressed.
        for frame_no in range(20, 100):
            call(tick, frame_no)
            if call.service():
                break
        self.assertEqual(call.mailbox() >> 24, 0x44)
        patterns[2][0] = True
        call(event, 2, 9, 1)
        call(tick, frame_no+1)
        self.assertEqual(messages, [], "a reply started before Note cannot verify the selection")
        for n in range(frame_no+2, frame_no+100):
            call.service()
            call(tick, n)
        self.assertEqual(messages, [0xab | 126 << 8 | 80 << 16])

    def test_refused_scan_never_guesses_then_retries(self):
        patterns = [[t != 5]*32 for t in range(8)]
        call, (init, tick, event), messages = blunt_module(4, patterns)
        call(init)
        call(event, 2, 9, 1)
        call(tick, 0)
        self.assertEqual(call.service(ok=False), list(range(4)))
        for tick_no in range(1, 20):
            call(tick, tick_no)
        self.assertEqual(messages, [], "refusing a read does not verify free tracks")
        for tick_no in range(20, 80):
            call(tick, tick_no)
            call.service()
        self.assertTrue(messages)
        self.assertTrue(all(m == (0xab | 126 << 8 | 86 << 16) for m in messages))

    def test_manual_selection_cancels_impatient_auto_pick(self):
        call, (init, tick, event), messages = blunt_module(4, [[False]*32 for _ in range(8)])
        call(init)
        call(event, 2, 9, 1)
        call(tick, 0)
        self.assertEqual(messages, [])
        # Explicitly select Track 5 before the result comes back.
        call(event, 2, 4, 1)
        for tick_no in range(1, 20):
            call.service()
            call(tick, tick_no)
        self.assertTrue(messages)
        self.assertTrue(all(m == (0xab | 126 << 8 | 85 << 16) for m in messages))

    def test_exiting_or_second_note_cancels_pending_auto_pick(self):
        for cancel in (9, 26):
            with self.subTest(cancel=cancel):
                call, (init, tick, event), messages = blunt_module(4, [[False]*32 for _ in range(8)])
                call(init)
                call(event, 2, 9, 1)
                call(tick, 0)
                self.assertEqual(messages, [])
                call(event, 2, cancel, 1)
                for tick_no in range(1, 20):
                    if not call(tick, tick_no):
                        break
                    call.service()
                self.assertTrue(all(m == (0xab | 126 << 8 | 80 << 16) for m in messages))

    def test_play_stays_green_while_the_beat_runs(self):
        # The module owns every light: without a clock entry Play went dark in Blunt.
        call, (init, tick, event), messages = blunt_module()
        self.assertTrue(call.clock)
        call(init)
        call(tick, 1)
        self.assertEqual(call.led(179), 16)
        call(call.clock, 1, 0, 120)   # START
        call(tick, 2)
        self.assertEqual(call.led(179), 185)
        call(call.clock, 3, 0, 120)   # STOP
        call(tick, 3)
        self.assertEqual(call.led(179), 16)

    def test_picker_closes_without_leaving_a_read_posted(self):
        call, (init, tick, event), messages = blunt_module(4, [[False]*32]*8)
        call(init)
        call(tick, 0)
        self.assertEqual(call.mailbox() >> 24, 0x50)   # a read is posted, not yet taken
        call(event, 2, 26, 1)
        self.assertEqual(call(tick, 1), 0)
        self.assertEqual(call.mailbox(), 0)            # withdrawn on exit

    def test_note_with_no_tracks_chosen_picks_them_and_stays_in_the_picker(self):
        # The Arrhythmia host keeps Shift for its own UI (devkit_abi3.c route()), so the
        # plain Note press must pick the tracks; it doesn't open the keyboard yet.
        call, (init, tick, event), messages = blunt_module()
        call(init)
        call(event, 2, 9, 1)
        call(event, 2, 9, 0)
        call(event, 1, 24, 256|100)
        call(tick, 1)
        self.assertEqual(messages, [0xab | 125 << 8 | 0x7c << 16])

    def test_a_tap_adds_or_removes_one_track(self):
        call, (init, tick, event), messages = blunt_module()
        call(init)
        call(event, 2, 9, 1)          # tracks 3-8
        call(event, 2, 3, 1)          # track 4 out
        call(event, 1, 5, 256|100)    # track 6 out
        call(event, 1, 0, 256|100)    # track 1 in
        call(tick, 1)
        self.assertEqual(messages, [0xab | 125 << 8 | 0x55 << 16])
        messages.clear()
        call(event, 2, 9, 1)          # tracks chosen: Note opens the keyboard
        call(event, 1, 24, 256|100)
        self.assertEqual(messages, [0xa5 | 24 << 8 | 50 << 16])

    def play(self, steps, lanes=(4, 5, 6)):
        beacon, heartbeat, _ = announcement(lanes)
        script = open_blunt(beacon, "80_Blunt.wav") + ["wait 60", heartbeat]
        for step in steps:
            script += [step, heartbeat]
        out, _, midi = run(script + ["wait 60"])
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return midi

    def test_pad_and_fm1_keys_share_the_chosen_tracks(self):
        # Pad semitone 0 is two octaves below FM-1 key 0 (pitch 53 at the default octave).
        midi = self.play([pad_word(24, 90), "wait 50", "key 7 down", "wait 50",
                          pad_word(48, 70), "wait 50", pad_word(24, 0), "wait 300"])
        ons = [(s, k) for _, s, k in note_events(midi) if s >> 4 == 9]
        self.assertEqual(ons, [(0x93, 29), (0x94, 60), (0x9a, 53)])
        self.assertIn("9A 35 46 -> USBH", midi.upper())
        offs = [(s, k) for _, s, k in note_events(midi) if s >> 4 == 8]
        self.assertEqual(offs, [(0x83, 29)])

    def test_rhythm_up_and_down_move_the_fm1_octave(self):
        midi = self.play([pad_word(127, 65), "wait 50", pad_word(24, 90), "wait 50", "key 0 down", "wait 50"])
        ons = [k for _, s, k in note_events(midi) if s >> 4 == 9]
        self.assertEqual(ons, [41, 65])


def knob_word(knob, detents):
    """A Blunt Rhythm-knob word (AF 80+knob, 64 + detents) as the FM-1's USB host receives it."""
    msg = 0xaf | ((80 + knob) << 8) | ((64 + detents) << 16)
    return "usbh pkt " + (msg*256 + 10).to_bytes(4, "little").hex()


class RhythmKnobsAndVoices(unittest.TestCase):
    """The Rhythm's eight knobs play the macros; Voices picks poly or mono per preset."""

    def test_module_forwards_knob_turns_once_tracks_are_chosen(self):
        call, (init, tick, event), messages = blunt_module()
        call(init)
        call(event, 5, 4, 3)               # no tracks yet: nothing
        self.assertEqual(messages, [])
        call(event, 1, 3, 256 | 100)
        call(event, 1, 3, 0)
        call(event, 5, 4, 3)
        call(event, 5, 0, 0xffff & -2)     # turned left two detents
        self.assertEqual(messages, [0xaf | 84 << 8 | 67 << 16, 0xaf | 80 << 8 | 62 << 16])

    def play(self, name, steps, keys=(), lanes=(4, 5, 6)):
        beacon, heartbeat, _ = announcement(lanes)
        script = open_blunt(beacon, name) + ["wait 60", heartbeat]
        for step in steps:
            script += [step, "wait 30", heartbeat]
        script += [f"key {k} down" for k in keys] + ["wait 200", heartbeat]
        out, _, midi = run(script)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        return midi

    def test_rhythm_knob_five_is_cutoff(self):
        midi = self.play("80_Blunt.wav", [knob_word(4, -27)])
        ccs = cc_events(midi)
        for ch in (3, 4, 10):
            self.assertEqual([v for _, s, k, v in ccs if s == 0xb0 + ch and k == 27][-1], 100)

    def test_held_mixer_turns_the_knobs_into_track_levels(self):
        call, (init, tick, event), messages = blunt_module()
        call(init)
        call(event, 1, 3, 256 | 100)
        call(event, 1, 3, 0)
        call(event, 2, 14, 1)              # hold Mixer
        call(event, 5, 0, 0xffff & -5)     # knob 1: the drum track down five
        call(event, 5, 3, 2)               # knob 4: a Buddy Play track
        call(event, 2, 14, 0)
        call(event, 5, 0, 1)               # Mixer released: the macro again
        self.assertEqual(messages, [0xaf | 48 << 8 | 59 << 16, 0xaf | 51 << 8 | 66 << 16,
                                    0xaf | 80 << 8 | 65 << 16])

    def test_mixer_sets_a_drum_level_and_buddy_play_output(self):
        def mix(knob, detents):
            msg = 0xaf | ((48 + knob) << 8) | ((64 + detents) << 16)
            return "usbh pkt " + (msg*256 + 10).to_bytes(4, "little").hex()
        midi = self.play("80_Blunt.wav", [mix(0, -30), mix(0, -10)])
        ccs = cc_events(midi)
        self.assertEqual([v for _, s, k, v in ccs if s == 0xb0 and k == 29], [70, 60])   # track 1 from 100
        quiet = self.play("80_Blunt.wav", [mix(3, -60)], keys=(7,))
        loud = self.play("80_Blunt.wav", [], keys=(7,))
        level = lambda m: max(v for _, s, k, v in cc_events(m) if s == 0xb3 and k == 29)
        self.assertLess(level(quiet), level(loud))                                     # Output on track 4
        self.assertFalse([1 for _, s, k, v in cc_events(quiet) if s == 0xb0])        # the drums untouched

    def test_held_sample_rec_turns_knobs_one_and_two_into_pitch_and_mod(self):
        call, (init, tick, event), messages = blunt_module()
        call(init)
        call(event, 1, 3, 256 | 100)
        call(event, 1, 3, 0)
        call(event, 2, 18, 1)              # hold Sample Rec
        call(event, 5, 0, 2)
        call(event, 5, 1, 5)
        call(event, 5, 6, 3)               # knob 7: Mod at 5.3 Hz
        call(event, 2, 18, 0)
        call(event, 5, 0, 1)
        self.assertEqual(messages, [0xaf | 88 << 8 | 66 << 16, 0xaf | 89 << 8 | 69 << 16,
                                    0xaf | 94 << 8 | 67 << 16, 0xaf | 80 << 8 | 65 << 16])

    def test_pitch_from_the_held_sample_rec_knob(self):
        midi = self.play("80_Blunt.wav", [knob_word(8, 63)])   # knob 1, slow: +2 semitones
        ccs = cc_events(midi)
        for ch in (3, 4, 10):
            self.assertEqual([v for _, s, k, v in ccs if s == 0xb0 + ch and k == 21][-1], 66)

    def test_knob_three_bends_a_whole_octave(self):
        midi = self.play("80_Blunt.wav", [knob_word(10, 63)])  # knob 3, fast: 12 semitones
        ccs = cc_events(midi)
        self.assertEqual([v for _, s, k, v in ccs if s == 0xb3 and k == 21][-1], 76)

    def test_wash_raises_reverb_and_echo_raises_delay(self):
        midi = self.play("80_Blunt.wav", [knob_word(12, 50), knob_word(13, 40)])
        ccs = cc_events(midi)
        reverb = [v for _, s, k, v in ccs if s == 0xb3 and k == 31][-1]
        delay = [v for _, s, k, v in ccs if s == 0xb3 and k == 32][-1]
        self.assertEqual((reverb, delay), (70, 40))

    def test_voices_poly_overrides_a_mono_preset(self):
        midi = self.play("80_Gilt.wav", ["spin SELECT 3", "turn K4 1"], keys=(7, 11, 14))
        ons = {s for _, s, _ in note_events(midi) if s >> 4 == 9}
        self.assertEqual(ons, {0x93, 0x94, 0x9a})

    def test_voices_mono_overrides_a_poly_preset(self):
        midi = self.play("80_Ember Bass.wav", ["spin SELECT 3", "turn K4 1", "turn K4 1"], keys=(7, 11, 14))
        ons = [(s, k) for _, s, k in note_events(midi) if s >> 4 == 9]
        self.assertEqual({s for s, _ in ons}, {0x93})
        self.assertEqual(ons[-1], (0x93, 67))
