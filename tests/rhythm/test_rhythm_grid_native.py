"""Run the shipped Thumb binary against the documented pattern mailbox."""
import struct
import unittest
from pathlib import Path

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_SP, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3


class NativeGrid(unittest.TestCase):
    def test_live_edit_conflict_and_save_handoff(self):
        self.exercise(False)

    def test_organ_save_retries_queue_and_projects_only_exits(self):
        self.exercise("save queue")

    def test_sequenced_roll_and_gate(self):
        self.exercise(True)

    def test_stack_two_pads_in_one_column(self):
        self.exercise("chord")

    def test_individual_and_held_gate_lights(self):
        self.exercise("gate group")

    def test_offscreen_chord_hints_on_occupied_edges(self):
        self.exercise("edge chords")

    def test_hold_one_drum_hit_and_lock_its_velocity(self):
        self.exercise("hit lock")

    def test_assignable_grid_shortcut_pin_and_transport(self):
        self.exercise("assignable grid")

    def test_all_slot_selectors_and_seventh_drum(self):
        self.exercise("slots")

    def test_mixer_note_is_one_arp_request_and_keeps_plain_buttons(self):
        self.exercise("arp chord")

    def test_record_number_selects_mode_without_changing_lane_or_arming(self):
        self.exercise("record mode")

    def test_held_mixer_macros_use_signed_pan_not_levels_or_toggle(self):
        self.exercise("mixer pan")

    def test_live_slot_colours(self):
        self.exercise("slot colours")

    def test_layout_editor(self):
        self.exercise("layout")
    def test_synth_slot_keyboard_and_drawn_notes(self):
        self.exercise("piano")

    def test_corner_hit_records_velocity_and_releases(self):
        self.exercise("kit")

    def test_patterns_hold_cues_a_section_on_the_bar_line(self):
        self.exercise("section cue")

    def test_held_kit_pad_keeps_start_drive_and_cutoff_for_a_step_lock(self):
        self.exercise("kit start")

    def test_track8_303_keyboard_macros_and_native_follow(self):
        self.exercise("303")

    def test_303_accent_slide_and_clean_release(self):
        self.exercise("303 accent slide release")

    def test_sample_track2_switches_while_drum_record_armed(self):
        self.exercise("drum arm track 2")

    def test_sample_hold_track2_opens_picker_after_hold_frames(self):
        self.exercise("track 2 hold")

    def test_sample_hold_track3_opens_picker_after_hold_frames(self):
        self.exercise("track 3 hold")

    def test_go_cr_restart_opens_track3_window_and_holds_it_while_running(self):
        self.exercise("cr view")

    def test_track3_note_extend_lights_tail_on_cr_pads(self):
        self.exercise("track 3 extend")

    def test_tracks_3_to_8_record_led_state(self):
        self.exercise("slot record led")

    def test_double_tap_stop_sends_midi_panic(self):
        self.exercise("double tap stop")

    def test_selected_track_button_pulses_in_tempo(self):
        self.exercise("track tempo pulse")

    def test_button_note_in_note_view_jumps_to_recorded_note_or_requests_sync(self):
        self.exercise("note jump")

    def exercise(self, synth):
        mod = (Path(__file__).resolve().parents[2] / 'rhythm-companion/02cbgrid.mod').read_bytes()
        magic, w1, w2, chk = struct.unpack_from('<4I', mod, len(mod) - 16)
        self.assertEqual(magic, 0x31585243)
        if w1 & 1:
            self.assertLessEqual((w2 & 0xFFFF) + (w2 >> 16), 0x3e00)
        # The SDK pad map is a literal table in the image (first word 0x18272625).
        PAD_MAP = mod[mod.index(bytes.fromhex('25262718')):][:96]
        _, _, _, init, frame, event, clock = struct.unpack_from('<7I', mod)
        cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        cpu.mem_map(0, 0x10000)
        cpu.mem_map(0x0806a000, 0x1000)
        cpu.mem_write(0x0806a570, struct.pack('<5I', 0x31485243, 4, 0, 0, 0))
        cpu.mem_map(0x08070000, 0x1000)
        cpu.mem_map(0x20000000, 0x50000)  # stock SRAM, empty: no applied-project beacon
        cpu.mem_write(0x0806a58c, struct.pack('<I',0x08070001))
        cpu.mem_write(0x08070000, bytes.fromhex('01207047'))  # return 1 (queued)
        notices=[]
        cpu.hook_add(UC_HOOK_CODE,lambda arm,*_:notices.append(arm.reg_read(UC_ARM_REG_R0)),
                     begin=0x08070000,end=0x08070001)
        cpu.mem_write(0x400, mod)
        q = 0x400 + len(mod)
        rows = [bytearray(160) for _ in range(8)]
        for track, steps in [(0, (0, 8, 10)), (1, (4, 12))]:
            for step in steps:
                rows[track][5*step:5*step+5] = bytes((72, 1, 115, 7, 0))

        def call(entry, *args):
            cpu.reg_write(UC_ARM_REG_SP, 0xf000)
            cpu.reg_write(UC_ARM_REG_LR, 0x9001)
            for reg, arg in zip((UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), (0x8000, *args)):
                cpu.reg_write(reg, arg)
            cpu.emu_start(0x400 + entry, 0x9000, count=50000)
            return cpu.reg_read(UC_ARM_REG_R0)

        def host(result=1):
            word, = struct.unpack('<I', cpu.mem_read(0x3f4, 4))
            self.assertEqual(word >> 24, 0x50)
            op, n, seq = cpu.mem_read(q + 4, 3)
            self.assertEqual(seq, (word >> 16) & 255)
            for i in range(n):
                e = q + 16 + i*328
                track = cpu.mem_read(e, 1)[0]
                if result == 1 and op == 1:
                    cpu.mem_write(q+8, struct.pack('<I', 19))
                    cpu.mem_write(e+4, struct.pack('<HH', 15, 15))
                    cpu.mem_write(e+8, bytes(rows[track])*2)
                elif result == 1 and op == 2:
                    self.assertEqual(cpu.mem_read(e+8, 160), rows[track])
                    rows[track][:] = cpu.mem_read(e+168, 160)
            cpu.mem_write(0x3f4, struct.pack('<I', (0x44<<24) | (seq<<16) | result))
            return op

        def tap(index):
            call(event, 1, index, 256+192)
            call(event, 1, index, 0)

        if synth=="hit lock":
            call(init);call(frame,0);host();call(frame,1)
            before=[bytes(r) for r in rows]
            call(event,1,0,448);call(event,5,1,-12);call(event,1,0,0)
            for i in range(2,25):
                call(frame,i)
                if cpu.mem_read(0x3f7,1)[0]==0x50:host()
            expected=bytearray(before[0]);expected[2]-=12
            self.assertEqual([expected,*before[1:]],rows)
            return
        if synth=="assignable grid":
            call(init);call(event,2,8,1);call(event,2,3,1);call(event,2,8,0)
            call(event,5,1,0xfffc)
            self.assertIn(0x3c6faf,notices)
            self.assertIn(0x0b77af,notices);self.assertIn(0x3c68ad,notices)
            call(event,2,1,1);tap(24)
            self.assertIn(0xab|(60<<8)|(9<<16),notices)
            call(event,2,13,1);call(event,2,13,0);self.assertIn(0x016bad,notices)  # View Lock acts on release
            call(event,2,16,1);call(event,2,17,1)
            call(event,2,16,0);call(event,2,17,0)
            self.assertEqual([n>>16 for n in notices if n&65535==0x6daf],[3])
            call(event,2,16,1);call(event,2,16,0)
            self.assertEqual([n>>16 for n in notices if n&65535==0x6daf],[3,1])
            return
        def pad(p):
            table=PAD_MAP;leds=cpu.mem_read(0x8000,224)
            return tuple(leds[table[3*p+k]] for k in range(3))

        if synth=="303":
            # docs/RHYTHM_303.md: Velocity points the keyboard at track 8 (the 303).
            # Mock the ABI-3 words: 4 note_port, 5 param, 6 ui. Each stub returns 1.
            calls={4:[],5:[]};ui=[0]
            for word,addr in ((4,0x08070100),(5,0x08070200),(6,0x08070300)):
                cpu.mem_write(0x0806a570+4*word,struct.pack('<I',addr|1))
                cpu.mem_write(addr,bytes.fromhex('01207047'))
            regs=(UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)
            for word in (4,5):
                cpu.hook_add(UC_HOOK_CODE,lambda arm,*_,w=word:calls[w].append(tuple(arm.reg_read(r) for r in regs)),
                             begin=0x08070000+0x100*(word-3),end=0x08070000+0x100*(word-3))
            def ui_stub(arm,*_):
                arm.reg_write(UC_ARM_REG_R0,ui[0])
            cpu.mem_write(0x08070300,bytes.fromhex('00bf7047'))  # nop; bx lr (the hook sets r0)
            cpu.hook_add(UC_HOOK_CODE,ui_stub,begin=0x08070300,end=0x08070300)
            ink=(180,160,220)                                            # slot 8's colour
            velocity_led=lambda:tuple(cpu.mem_read(0x8000+27,2))
            call(init);call(frame,1);host()
            call(event,2,10,1);call(event,2,10,0);call(frame,2)
            self.assertEqual(velocity_led(),(0,0))                       # Note view: Velocity does nothing
            call(event,2,8,1);call(event,2,8,0)                          # Sample
            call(event,2,10,1);call(event,2,10,0);call(frame,2)
            self.assertEqual(velocity_led(),(150,150))
            self.assertEqual(pad(24),ink)                                # the 303 keyboard: slot 8 keys
            notices.clear()
            call(event,1,24,448)                                         # lower C, velocity 96
            call(event,1,25,256+255)                                     # D while C sounds: accent 127, a slide
            call(event,1,24,0)                                           # C is no longer sounding: no note off
            call(event,1,25,0)
            self.assertEqual(calls[4],[(7,36,96,1),(7,38,127,1),(7,38,0,1)])
            self.assertFalse([n for n in notices if n&255==0xa5])        # nothing reaches the FM-1 keyboard
            self.assertGreaterEqual(calls[4][1][2],100)                   # the engine's accent threshold
            calls[4].clear()
            call(event,1,8,448);call(event,1,31,448)                     # the two pads of the shared C
            call(event,1,8,0);call(event,1,31,0)
            self.assertEqual(calls[4],[(7,48,96,1),(7,48,0,1)])
            calls[4].clear()
            for _ in range(6):call(event,2,20,1);call(event,2,20,0)       # Up: a local octave, top C6
            call(event,1,24,448);call(event,1,24,0)
            call(event,2,19,1);call(event,2,19,0)
            call(event,1,24,448)
            for _ in range(6):call(event,2,19,1);call(event,2,19,0)       # Down while held: its own release
            call(event,1,24,0)
            call(event,1,24,448);call(event,1,24,0)
            self.assertEqual(calls[4],[(7,84,96,1),(7,84,0,1),(7,72,96,1),(7,72,0,1),(7,24,96,1),(7,24,0,1)])
            self.assertFalse([n for n in notices if n&255==0xa5])
            # Knobs: relative turns from 64, clamped, as host_param(7, 6+k, v).
            call(event,5,0,3);call(event,5,0,0xfffe)                     # +3, then -2 (signed 16-bit)
            call(event,5,7,0xff9c);call(event,5,7,300);call(event,5,7,0xffff)
            self.assertEqual([c[:3] for c in calls[5]],[(7,6,67),(7,6,65),(7,13,0),(7,13,127),(7,13,126)])
            call(frame,3)
            self.assertEqual(pad(7),(220,225,235))                       # the turned knob is white
            self.assertEqual(pad(0),tuple(c>>3 for c in ink))            # the other knobs dim
            self.assertEqual([pad(p) for p in range(8,32)],[ink]*24)      # 126: the bar is full
            calls[5].clear();call(event,5,1,0)                           # a zero step still shows macro 2 (64)
            call(frame,4)
            self.assertEqual([c[:3] for c in calls[5]],[(7,7,64)])
            self.assertEqual([pad(p)==ink for p in range(8,32)],[True]*12+[False]*12)
            for i in range(5,100):call(frame,i)
            self.assertEqual(pad(1),tuple(c>>3 for c in ink))           # overlay gone: a black key again
            # Mixer held: the knobs pan the slot instead; Note view: they edit as before.
            calls[5].clear();notices.clear()
            call(event,2,14,1);call(event,5,2,4);call(event,2,14,0)
            self.assertEqual(calls[5],[]);self.assertIn(0xaf|(50<<8)|(68<<16),notices)
            # A number key returns to the FM-1 keyboard.
            call(event,2,7,1);call(event,2,7,0);call(frame,100)
            self.assertEqual(velocity_led(),(0,0))
            notices.clear();calls[4].clear()
            call(event,1,24,448);call(event,1,24,0)
            self.assertEqual(calls[4],[]);self.assertIn(0xa5|(24<<8)|(96<<16),notices)
            # host_ui: native track 8 in front, Sample or Note view, selects the 303 keyboard.
            ui[0]=0x80010207;call(frame,101)                             # Velocity view: no
            self.assertEqual(velocity_led(),(0,0))
            ui[0]=0x80000007;call(frame,102)                             # another page in front: no
            self.assertEqual(velocity_led(),(0,0))
            ui[0]=0x80010107;call(event,1,24,448);call(frame,103)        # a held key defers the change
            self.assertEqual(velocity_led(),(0,0))
            call(event,1,24,0);call(frame,104)
            self.assertEqual(velocity_led(),(150,150))
            call(event,2,3,1);call(event,2,3,0);call(frame,105)          # the owner picks slot 4: it stays
            self.assertEqual(velocity_led(),(0,0))
            call(event,2,8,1);call(event,2,8,0);call(frame,106)          # Sample again: still no fight
            self.assertEqual(velocity_led(),(0,0))
            ui[0]=0x80010003;call(frame,107);ui[0]=0x80010007;call(frame,108)
            self.assertEqual(velocity_led(),(150,150))
            ui[0]=0x80010002;call(frame,109)                             # native leaves track 8
            self.assertEqual(velocity_led(),(0,0))
            ui[0]=0x80010707;call(frame,110)                             # expanded Note view (7): yes
            self.assertEqual(velocity_led(),(150,150))
            ui[0]=0x80010002;call(frame,111)
            ui[0]=0x80010307;call(frame,112)                             # any other view: no
            self.assertEqual(velocity_led(),(0,0))
            return
        if synth=="303 accent slide release":
            # Mock ABI-3 note_port (word 4) to verify 303 accent, legato slide, and clean release.
            calls4=[]
            cpu.mem_write(0x0806a570+16,struct.pack('<I',0x08070101))
            cpu.mem_write(0x08070100,bytes.fromhex('01207047'))
            regs=(UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)
            cpu.hook_add(UC_HOOK_CODE,lambda arm,*_:calls4.append(tuple(arm.reg_read(r) for r in regs)),
                         begin=0x08070100,end=0x08070100)
            call(init);call(frame,1);host()
            call(event,2,8,1);call(event,2,8,0)                          # Sample view
            call(event,2,10,1);call(event,2,10,0);call(frame,2)          # Velocity -> 303 mode
            notices.clear()
            # 1. Accent threshold: vel < 100 is non-accented; vel >= 100 is accented.
            call(event,1,24,256+198)                                     # C3, vel 99 (< 100)
            call(event,1,24,0)
            call(event,1,24,256+200)                                     # C3, vel 100 (>= 100, accent)
            call(event,1,24,0)
            self.assertEqual(calls4,[(7,36,99,1),(7,36,0,1),(7,36,100,1),(7,36,0,1)])
            self.assertLess(calls4[0][2],100)
            self.assertGreaterEqual(calls4[2][2],100)
            # 2. Legato slide: pressing D3 while C3 is held sends D3 with no premature note-off,
            #    releasing C3 while D3 sounds does not cut D3, and lifting D3 cleanly releases.
            calls4.clear()
            call(event,1,24,448)                                         # C3, vel 96
            call(event,1,25,256+255)                                     # D3 while C3 held: vel 127 (>= 100)
            self.assertEqual(calls4,[(7,36,96,1),(7,38,127,1)])
            self.assertGreaterEqual(calls4[1][2],100)
            call(event,1,24,0)                                           # Lift C3: no premature note-off
            self.assertEqual(calls4,[(7,36,96,1),(7,38,127,1)])
            call(event,1,25,0)                                           # Lift D3: clean release
            self.assertEqual(calls4,[(7,36,96,1),(7,38,127,1),(7,38,0,1)])
            self.assertFalse([n for n in notices if n&255==0xa5])
            # 3. Double-tap Stop: cleanly releases held 303 note and suppresses duplicate off on lift.
            calls4.clear();notices.clear()
            call(event,1,26,256+220)                                     # E3, vel 110 (>= 100)
            self.assertEqual(calls4,[(7,40,110,1)])
            call(event,2,17,1);call(event,2,17,0)
            call(frame,10)
            call(event,2,17,1);call(event,2,17,0)
            self.assertIn(0x7bbc,notices)
            self.assertIn(0x7bbe,notices)
            self.assertEqual(calls4,[(7,40,110,1),(7,40,0,1)])
            call(event,1,26,0)                                           # Lift E3 after panic: no duplicate off
            self.assertEqual(calls4,[(7,40,110,1),(7,40,0,1)])
            return
            self.assertEqual(velocity_led(),(0,0))
            return
        if synth=="save queue":
            for button in (25,26):
                call(init);call(event,2,8,1);call(event,2,8,0)
                call(event,2,4,1);call(event,2,4,0)
                notices.clear()
                call(event,2,button,1);call(event,2,button,0)
                if button==25:
                    # A second stub avoids reusing Unicorn's translated return-1 block.
                    cpu.mem_write(0x08070010,bytes.fromhex("00207047"))
                    cpu.mem_write(0x0806a58c,struct.pack("<I",0x08070011))
                    self.assertEqual(call(frame,1),1)
                    notices.clear()
                    cpu.mem_write(0x0806a58c,struct.pack("<I",0x08070001))
                self.assertEqual(call(frame,2),0)
                self.assertEqual(notices.count(0x014baf),int(button==25))
            return
        if synth=="record mode":
            for slot, cc, mode in [(0, 115, 1), (1, 118, 4), (3, 109, 4)]:
                call(init);call(event,2,8,1);call(event,2,8,0)
                call(event,2,slot,1);call(event,2,slot,0)
                if slot == 1:
                    notices.clear()
                    call(event,2,14,1);call(event,2,9,1);call(event,2,9,0);call(event,2,14,0)
                    self.assertEqual(notices,[0x015caf])
                for index in (6, 7):
                    notices.clear()
                    call(event,2,16,1);call(event,2,index,1)
                    # Either finger may lift first.
                    first, second = (index, 16) if index == 6 else (16, index)
                    call(event,2,first,0);call(event,2,second,0)
                    self.assertEqual(notices, [0xaf | cc << 8 | (mode + index - 6) << 16])
                notices.clear()
                call(event,2,7,1);call(event,2,7,0)
                self.assertIn(0x075daf, notices)
            return

        if synth=="arp chord":
            call(init);call(event,2,8,1);call(event,2,8,0)
            call(event,2,3,1);call(event,2,3,0)
            for ready in (True, False):
                cpu.mem_write(0x08070000, bytes((int(ready),0x20,0x70,0x47)))
                notices.clear()
                call(event,2,14,1)
                call(event,2,9,1);call(event,2,9,1);call(event,2,9,0)
                call(event,2,14,0)
                self.assertEqual(notices,[0x035caf])  # even a full queue must not replay or open Mixer
            cpu.mem_write(0x08070000, bytes.fromhex("01207047"))
            notices.clear()
            call(event,2,14,1);call(event,2,14,0)
            self.assertEqual(notices,[0x015faf])
            notices.clear()
            call(event,2,9,1);call(event,2,9,0)
            self.assertIn(0x68ad, [v & 0xffff for v in notices])  # normal Note publishes roll base
            return

        if synth=="slot colours":
            call(init)
            call(event,2,8,1);call(event,2,8,0)
            call(event,2,3,1);call(event,2,3,0)
            self.assertIn(0x035daf,notices)  # number 4 explicitly selects an engine in Sample
            call(event,2,9,1);call(event,2,3,1);call(event,2,3,0)
            self.assertIn(0x0b5daf,notices)  # the bridge can distinguish a number on the Note grid
            call(event,2,8,1);call(event,2,8,0)
            call(event,1,24,448)  # keep sounding while recolouring its slot
            call(event,2,14,1);call(frame,1)
            self.assertEqual(pad(3),(164,92,224))
            notices.clear()
            call(event,2,3,1);call(event,2,3,0);call(frame,2)
            self.assertEqual(pad(3),(104,216,132))
            self.assertEqual(pad(2),(64,112,232))
            self.assertEqual(pad(24),(220,225,235))
            call(event,2,14,0)
            self.assertEqual(notices,[0x1c5eaf])  # no mixer toggle, note-off or slot switch
            call(event,1,24,0);call(frame,3)
            self.assertEqual(pad(24),(104,216,132))
            for knob,control in enumerate([96,111,82,83,84,85,86,87]):
                notices.clear();call(event,5,knob,-3)
                self.assertEqual(notices,[(61<<16)|(control<<8)|0xaf])
            notices.clear()  # a bridge joining late gets all eight assignments
            for tick in range(128,256,16):call(frame,tick)
            self.assertEqual([v>>16 for v in notices if v&65535==0x5eaf],
                             [0,9,18,28,36,45,54,63])
            return
        if synth=="mixer pan":
            call(init)
            notices.clear()
            call(event,2,14,1)
            call(event,5,2,0xfffd)  # slot 3 pans left by three
            call(event,5,3,5)       # slot 4 pans right by five
            call(event,2,14,0)
            self.assertEqual(notices,[(61<<16)|0x32af,(69<<16)|0x33af])
            notices.clear()
            call(event,5,2,0xfffd)  # same macro again without Mixer sends level
            call(event,2,14,1);call(event,2,14,0)
            self.assertEqual(notices,[(61<<16)|0x52af,0x015faf])
            return
        if synth=="piano":
            # docs/SYNTH_PADS.md: slots 3-8 show a two-octave keyboard in Sample view.
            call(init);call(event,2,8,1);call(event,2,8,0)
            call(event,2,3,1);call(event,2,3,0);call(frame,1)
            purple=(164,92,224)                                          # slot 4's colour
            self.assertEqual(pad(24),purple)                             # lower C: bright root
            self.assertEqual(pad(8),purple)                              # upper C
            self.assertEqual(pad(25),tuple(c>>2 for c in purple))       # D: white key, dim
            self.assertEqual(pad(17),tuple(c>>3 for c in purple))       # C#: black key, dimmer
            for gap in (16,19,23,0,3,7):self.assertEqual(pad(gap),(0,0,0))
            call(event,1,24,448);call(frame,2)
            self.assertIn(0xa5|(24<<8)|(96<<16),notices)                # note 24 = lower C, no shift
            self.assertEqual(pad(24),(220,225,235))                      # held
            call(event,1,24,0);call(frame,3)
            self.assertIn(0xa5|(24<<8),notices);self.assertEqual(pad(24),purple)
            for slot in (1, 3):  # Primary WTS and an assignable synth share the keyboard.
                call(event,2,slot,1);call(event,2,slot,0);call(frame,3)
                notices.clear()
                for pos in range(32):
                    call(event,1,pos,448);call(event,1,pos,0)
                ons=[(n>>8)&127 for n in notices if n&255==0xa5 and n>>16]
                self.assertEqual(sorted(ons),sorted([*range(24,49),36]))
                self.assertEqual(pad(15),pad(8))
                self.assertEqual(pad(31),pad(24))
                for first,second in ((31,8),(8,31)):
                    notices.clear()
                    call(event,1,first,448);call(event,1,second,448);call(frame,3)
                    self.assertEqual(pad(first),(220,225,235))
                    self.assertEqual(pad(second),(220,225,235))
                    call(event,1,first,0);call(frame,3)
                    self.assertEqual(pad(second),(220,225,235))
                    self.assertEqual(pad(first),pad(24))
                    self.assertEqual([n for n in notices if n&255==0xa5],[0xa5|(36<<8)|(96<<16)])
                    call(event,1,second,0)
                    self.assertEqual(notices[-1],0xa5|(36<<8))
                call(event,2,20,1);call(event,2,20,0)
                call(event,2,19,1);call(event,2,19,0)
                self.assertIn(0xa5|(127<<8)|(65<<16),notices)
                self.assertIn(0xa5|(127<<8)|(63<<16),notices)
            # Note view: a tapped note lights at once and a second tap clears it.
            call(event,2,9,1);call(event,2,9,0);call(frame,4)
            self.assertEqual(pad(26),(8,16,24))
            tap(26);call(frame,5)
            self.assertIn(0xab|(60<<8)|(3<<16),notices)                 # row 3 = base 60, step 3
            self.assertEqual(pad(26),(55,150,215))
            call(event,2,1,1);call(event,2,1,0);call(frame,6)            # page 2: its own notes
            self.assertEqual(pad(26),(8,16,24))
            call(event,2,0,1);call(event,2,0,0);call(frame,7)
            self.assertEqual(pad(26),(55,150,215))
            tap(26);call(frame,8);self.assertEqual(pad(26),(8,16,24))
            tap(26);call(event,2,20,1);call(frame,9)                     # moving the pitch window clears the view
            self.assertEqual(pad(26),(8,16,24))
            return
        if synth=="slots":
            before=len(notices)
            call(event,2,14,1);call(event,2,14,0)
            self.assertEqual(notices[before:],[0x015faf])  # one mixer gesture, no transport or save
            call(init);call(event,2,8,1);call(event,2,8,0)
            for slot in range(2,8):
                call(event,2,slot,1);call(frame,slot)
                self.assertIn(0x77af|((8+slot)<<16),notices)
                if slot<7:
                    call(event,2,slot,0);call(event,5,0,2)
                    self.assertEqual(notices[-1],0x4260af)  # relative Tune on each assignable slot
            call(event,2,20,1);call(event,2,20,0)  # up while holding slot 8
            call(event,5,0,4)
            self.assertNotIn(0x4460af,notices)
            call(event,5,1,0xfffc)                 # Start down one detent
            call(event,2,7,0)                      # release commits
            call(event,5,0,4);call(event,5,0,0xfffc)
            self.assertIn(0x4460af,notices)
            self.assertIn(0x3c60af,notices)
            for action in [1,0,2]:
                self.assertIn(0x6caf | ((7*4+action)<<16),notices)
            self.assertFalse(any(n&65535==0x6faf for n in notices))
            call(event,1,20,448);call(event,1,20,0)   # a synth slot's pad plays its keyboard (F#), not a drum
            self.assertIn(0xa5|(30<<8)|(96<<16),notices);self.assertIn(0xa5|(30<<8),notices)
            call(event,2,0,1);call(frame,10)
            call(event,1,30,448);call(frame,11);call(event,1,30,0)
            self.assertIn(0x0774af,notices)
            self.assertIn(0x4072af,notices)
            return
        if synth=="edge chords":
            for i,mark in enumerate(b"JQ71"):
                rows[6][(16+i)*5]=mark
            for step,pitch in [(0,58),(1,58),(4,66),(5,66)]:
                rows[6][step*5:step*5+5]=bytes((pitch+12,1,96,7,0))
                rows[6][(step+16)*5+2]=5
            call(init);call(event,2,8,1);call(event,2,1,1);call(event,2,8,0)
            call(frame,0);host();call(frame,1)
            # Add a visible note sharing each offscreen onset, tied into the next column.
            for pad in (24,4):
                tap(pad);call(event,1,pad,448);call(event,5,3,8);call(event,1,pad,0)
            def colours(t):
                call(frame,t)
                # Bottom step 1/2, top step 5/6, bottom step 3 (tail only).
                return [tuple(cpu.mem_read(0x8000+i,1)[0] for i in channels)
                        for channels in [(10,11,12),(76,77,78),(156,157,158),
                                         (159,144,145),(79,64,65)]]
            low,high=colours(0),colours(94)
            for i in range(4):
                self.assertGreater(high[i][0],low[i][0])
                self.assertEqual(high[i][1:],low[i][1:])
            self.assertEqual(low[0][1:],(150,215))
            self.assertEqual(low[1][1:],(52,92))
            self.assertEqual(low[0],low[2])
            self.assertEqual(low[1],low[3])
            self.assertEqual(low[4],high[4])
            call(clock,1,0,100);call(clock,2,0,100)
            self.assertEqual(colours(94)[0],tuple(a+b for a,b in zip(high[0],(110,55,30))))
            call(clock,2,6,100)
            self.assertEqual(colours(94)[1],tuple(a+b for a,b in zip(high[1],(60,60,64))))
            call(event,1,24,448)
            self.assertEqual(colours(94)[0],(220,225,245))
            return
        if synth=="gate group":
            for i,mark in enumerate(b"JQ71"):rows[6][(16+i)*5]=mark
            rows[6][:5]=bytes((72,1,110,7,0));rows[6][82]=12
            call(init);call(event,2,8,1);call(event,2,1,1);call(event,2,8,0)
            def advance(t):
                call(frame,t)
                if cpu.mem_read(0x3f7,1)[0]==0x50:host()
            for i in range(4):advance(i)
            tap(8)  # D, alongside the native C on step 1
            call(event,1,8,448);call(event,5,3,8);call(event,1,8,0)
            for i in range(4,10):advance(i)
            self.assertEqual(cpu.mem_read(0x8000+95,1)[0],92) # D, step 3 tail
            self.assertEqual(cpu.mem_read(0x8000+65,1)[0],15) # C, step 3 empty
            for pad in (8,24):call(event,1,pad,448)
            call(event,5,3,6)
            for pad in (8,24):call(event,1,pad,0)
            for i in range(10,42):advance(i)
            self.assertEqual(rows[6][82],18)
            self.assertEqual(cpu.mem_read(0x8000+82,1)[0],92) # D reaches step 4
            self.assertEqual(cpu.mem_read(0x8000+65,1)[0],92) # C reaches step 3
            self.assertIn(0xa8|(60<<8)|(70<<16),notices)
            self.assertIn(0xa8|(62<<8)|(70<<16),notices)
            call(event,1,24,448)
            for i in range(42,77):advance(i)
            tap(28);call(event,1,24,0)  # C at step 1 tied through step 5
            for i in range(77,99):advance(i)
            self.assertEqual(rows[6][82],30)
            self.assertIn(0xa9|(60<<8)|(30<<16),notices)
            self.assertNotIn(0xab|(60<<8)|(5<<16),notices)
            return
        if synth=="chord":
            for i,mark in enumerate(b"JQ71"):rows[6][(16+i)*5]=mark
            rows[6][:5]=bytes((72,1,110,7,0));rows[6][82]=12
            call(init);call(event,2,8,1);call(event,2,1,1);call(event,2,8,0)
            call(frame,0);host();call(frame,1)
            baseline=bytes(rows[6])
            tap(8);tap(0);call(frame,2)
            self.assertIn(0xab|(62<<8)|(1<<16),notices)
            self.assertIn(0xab|(63<<8)|(1<<16),notices)
            self.assertEqual(rows[6],baseline)
            tap(8);call(frame,3)
            self.assertEqual(rows[6],baseline)
            # Both fingers leave an empty column before the host services a write.
            for pad in (25,9):call(event,1,pad,256+192)
            for pad in (25,9):call(event,1,pad,0)
            for tick in range(4,35):
                call(frame,tick)
                if cpu.mem_read(0x3f7,1)[0]==0x50:host()
            self.assertEqual(rows[6][5:7],bytes((72,1)))
            self.assertIn(0xab|(62<<8)|(2<<16),notices)
            return
        if synth=="layout":
            call(init);call(frame,0);host();call(frame,1)
            call(event,2,8,1);call(event,2,8,0)
            call(event,2,12,1);call(event,2,1,1)
            tap(0);call(event,2,12,1)
            for i in range(9):call(frame,i)
            positions=[(v>>16)&127 for v in notices if v&255==175 and 56<=((v>>8)&127)<=63]
            self.assertEqual(positions[-8:],[0,1,2,8,9,10,16,17])
            self.assertFalse([v for v in notices if v&255==175 and 80<=((v>>8)&127)<=90])  # knob turns keep AF 80..87
            tap(9);self.assertIn(0x0574af,notices)
            self.assertFalse(any(rows[4]))
            return
        if synth=="section cue":
            # docs/SEQUENCER_GESTURES.md: hold Patterns, tap pad 1 (Verse) or 2 (Fill).
            call(init);call(frame,0);host();call(frame,1)
            follow=lambda:cpu.mem_read(0x8000+200,1)[0]
            white,dim,green,off=(200,205,215),(14,14,18),(40,210,70),(4,24,8)
            notices.clear()
            call(event,2,13,1);tap(1);call(event,2,13,0)        # stopped: the launcher has no bar line
            self.assertFalse([n for n in notices if n&65535==0x78af])
            call(frame,2);self.assertEqual(follow(),170)          # a used hold is not a View Lock tap
            call(clock,1,0,100);call(clock,2,0,100)
            call(event,2,13,1);call(frame,3)
            self.assertEqual((pad(0),pad(1)),(white,dim))         # Verse live
            notices.clear();tap(1);tap(9)                         # Fill; other pads do nothing
            self.assertEqual(notices,[0x0278af])
            call(frame,4)
            self.assertFalse([n for n in notices if n&65535 in (0x77af,0x74af)])
            self.assertEqual((pad(0),pad(1),follow()),(white,green,220))
            call(clock,2,12,100);call(frame,5)                     # flashes in tempo
            self.assertEqual((pad(1),follow()),(off,0))
            call(event,2,13,0);call(clock,2,95,100);call(frame,6)
            self.assertNotIn(pad(1),(off,green,dim,white))        # pads return to the grid; Patterns flashes
            self.assertEqual(follow(),0)
            call(clock,2,0,100);call(event,2,13,1);call(frame,7)   # the bar line lands it
            self.assertEqual((pad(0),pad(1),follow()),(dim,white,170))
            notices.clear();tap(0);tap(0);tap(1)                   # cue Verse, cancel it; the live pad does nothing
            self.assertEqual(notices,[0x0178af,0x78af])
            call(clock,2,95,100);call(clock,2,0,100);call(frame,8)
            self.assertEqual((pad(0),pad(1)),(dim,white))
            tap(0);call(clock,3,0,100);call(frame,9)               # Stop drops a waiting cue
            self.assertEqual((pad(0),pad(1),follow()),(dim,white,170))
            call(event,2,13,0)
            call(event,2,13,1);call(event,2,13,0);call(frame,10)   # a plain tap is still View Lock
            self.assertEqual(follow(),8)
            return
        if synth=="kit start":
            call(init);call(frame,0);host();call(frame,1)
            call(event,2,8,1);call(event,2,8,0)                    # Sample: the kit
            call(event,1,20,448);call(frame,2)
            self.assertIn(0x0172af,notices)                        # pad 1 held
            notices.clear()
            call(event,5,1,0xfffd);call(event,5,0,2);call(event,5,2,3)
            self.assertEqual(notices,[(61<<16)|(111<<8)|0xaf])     # Start, not Tune or knob 3, for the held hit
            notices.clear()
            call(event,5,4,5);call(event,5,6,0xfff6)              # Distortion and LP Filter lock it too
            self.assertEqual(notices,[(69<<16)|(84<<8)|0xaf,(54<<16)|(86<<8)|0xaf])
            call(event,1,20,0)
            call(event,2,9,1);call(event,2,9,0)                    # Note view keeps velocity on a held step
            call(event,1,0,448);notices.clear();call(event,5,1,0xfffd)
            self.assertFalse([n for n in notices if n&65535==0x6faf])
            return
        if synth=="track 2 hold":
            call(init)
            # Tap and release Sample to enter Sample view, then short-tap 2 (< 33 frames): no picker open.
            call(event,2,8,1);call(event,2,8,0);call(frame,1);notices.clear()
            call(event,2,1,1)
            for f in range(2,34):
                call(frame,f)
            call(event,2,1,0);call(frame,34)
            self.assertIn(0x015daf,notices)
            self.assertIn(0x0977af,notices)
            self.assertNotIn(0x076caf,notices)
            # Hold 2 for >= 33 frames in Sample view: emits 0x076caf once; release does not emit commit.
            notices.clear()
            call(event,2,1,1)
            for f in range(35,80):
                call(frame,f)
            self.assertEqual(notices.count(0x076caf),1)
            call(event,2,1,0);call(frame,80)
            self.assertNotIn(0x066caf,notices)
            # In Note view, holding 2 pages instead of opening the Track 2 picker.
            call(event,2,9,1);call(event,2,9,0);call(frame,81);notices.clear()
            call(event,2,1,1)
            for f in range(82,120):
                call(frame,f)
            call(event,2,1,0)
            self.assertIn(0x095daf,notices)
            self.assertNotIn(0x076caf,notices)
            # Holding Sample + 2 does not open the Track 2 picker.
            call(event,2,8,1);call(frame,121);notices.clear()
            call(event,2,1,1)
            for f in range(122,160):
                call(frame,f)
            call(event,2,1,0);call(event,2,8,0)
            self.assertNotIn(0x076caf,notices)
            return
        if synth=="track 3 hold":
            call(init)
            call(event,2,8,1);call(event,2,8,0);call(frame,1);notices.clear()
            call(event,2,2,1)
            for f in range(2,45):
                call(frame,f)
            self.assertEqual(notices.count(0x0b6caf),1)
            call(event,2,2,0);call(frame,45)
            self.assertIn(0x0a6caf,notices)
            return
        if synth=="track 3 extend":
            call(init)
            call(event,2,8,1);call(event,2,8,0);call(event,2,2,1);call(event,2,2,0)
            call(event,2,9,1);call(event,2,9,0);call(frame,1);notices.clear()
            # Hold pad 0 for >= 33 frames, then tap pad 2 on the same row to extend.
            call(event,1,0,448)
            for f in range(2,40):
                call(frame,f)
            call(event,1,2,448);call(event,1,2,0);call(event,1,0,0)
            call(frame,40)
            self.assertIn(0xa9|(63<<8)|(18<<16),notices)
            # Pads 0, 1, 2 on row 0 should all be lit in drawn color (blue > 100), pad 3 unlit (blue < 50).
            lit=[cpu.mem_read(0x8000+PAD_MAP[3*p+2],1)[0] for p in range(4)]
            self.assertGreater(lit[0],100)
            self.assertGreater(lit[1],100)
            self.assertGreater(lit[2],100)
            self.assertLess(lit[3],50)
            return
        if synth=="drum arm track 2":
            call(init);call(frame,0);host();call(frame,1)
            call(event,2,8,1);call(event,2,8,0)                    # Sample: Drum Kit
            call(event,2,16,1);call(event,2,16,0);call(frame,2)    # Record armed (drum_arm == 1)
            self.assertEqual(cpu.mem_read(0x3d9,1)[0],1)
            notices.clear()
            call(event,2,1,1);call(event,2,1,0);call(frame,3)      # Sample -> Track 2
            self.assertIn(0x015daf,notices)                        # AF 5D 01
            self.assertIn(0x0977af,notices)                        # AF 77 09
            self.assertEqual(cpu.mem_read(0x3d9,1)[0],0)           # drum_arm cleared
            self.assertEqual(cpu.mem_read(0x8000+188,1)[0],30)     # synth_selected == 1 (away from Drum Kit)
            return
        if synth=="slot record led":
            call(init);call(frame,0);host();call(frame,1)
            call(event,2,8,1);call(event,2,8,0)                    # Sample
            call(event,2,4,1);call(event,2,4,0);call(frame,2)      # Track 5 (engine_slot == 4)
            self.assertEqual(cpu.mem_read(0x8000+188,1)[0],30)     # Record available on Track 5
            notices.clear()
            call(event,2,16,1);call(event,2,16,0)                  # Record tap -> armed
            self.assertIn(0x016daf,notices)
            call(frame,20)
            self.assertGreaterEqual(cpu.mem_read(0x8000+188,1)[0],50)
            call(frame,94)
            self.assertEqual(cpu.mem_read(0x8000+188,1)[0],200)    # slow_pulse peak at frame 94
            call(event,2,16,1);call(event,2,16,0);call(frame,95)   # Record tap -> disarm
            self.assertEqual(cpu.mem_read(0x8000+188,1)[0],30)
            notices.clear()
            call(event,2,16,1);call(event,2,17,1)                  # Rec+Play -> armed
            call(event,2,16,0);call(event,2,17,0);call(frame,94)
            self.assertIn(0x036daf,notices)
            self.assertEqual(cpu.mem_read(0x8000+188,1)[0],200)
            call(clock,3,0,100);call(frame,94)                     # Stop clears slot_rec
            self.assertEqual(cpu.mem_read(0x8000+188,1)[0],30)
            call(event,2,16,1);call(event,2,16,0);call(frame,94)   # Re-arm, then switch to Track 1
            self.assertEqual(cpu.mem_read(0x8000+188,1)[0],200)
            call(event,2,0,1);call(event,2,0,0);call(frame,94)
            self.assertEqual(cpu.mem_read(0x8000+188,1)[0],0)
            return
        if synth=="double tap stop":
            # Mock ABI-3 note_port (word 4) to verify 303 silence on panic too.
            calls4=[]
            cpu.mem_write(0x0806a570+16,struct.pack('<I',0x08070101))
            cpu.mem_write(0x08070100,bytes.fromhex('01207047'))
            regs=(UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)
            cpu.hook_add(UC_HOOK_CODE,lambda arm,*_:calls4.append(tuple(arm.reg_read(r) for r in regs)),
                         begin=0x08070100,end=0x08070100)
            call(init);call(frame,0);host();call(frame,1)
            call(event,2,8,1);call(event,2,8,0)                    # Sample
            call(event,2,10,1);call(event,2,10,0)                  # Velocity -> 303 mode
            call(event,1,24,448)                                   # Sound 303 note
            self.assertEqual(len(calls4),1)
            notices.clear()
            call(event,2,17,1);call(event,2,17,0)                  # First Stop/Play tap
            self.assertNotIn(0x7bbc,notices)
            self.assertNotIn(0x7bbe,notices)
            call(frame,10)
            call(event,2,17,1);call(event,2,17,0)                  # Second tap within HOLD_FRAMES -> Panic
            self.assertIn(0x7bbc,notices)
            self.assertIn(0x7bbe,notices)
            self.assertEqual(calls4[-1][:3],(7,calls4[0][1],0))    # 303 note silenced
            # Taps separated by > HOLD_FRAMES (33 frames) must NOT panic.
            notices.clear()
            call(event,2,17,1);call(event,2,17,0)
            for f in range(11,46):call(frame,f)
            call(event,2,17,1);call(event,2,17,0)
            self.assertNotIn(0x7bbc,notices)
            self.assertNotIn(0x7bbe,notices)
            return
        if synth=="track tempo pulse":
            call(init);call(frame,0);host();call(frame,1)
            call(event,2,8,1);call(event,2,8,0)                    # Sample
            call(event,2,2,1);call(event,2,2,0)                    # Track 3 (page_led[2] == 111)
            call(frame,2)
            self.assertEqual(cpu.mem_read(0x8000+111,1)[0],210)    # Stopped: solid 210
            call(clock,1,0,100)
            call(clock,2,0,100);call(frame,3)                      # On-beat (pulse 0): 210
            self.assertEqual(cpu.mem_read(0x8000+111,1)[0],210)
            call(clock,2,12,100);call(frame,4)                     # Off-beat (pulse 12): 120
            self.assertEqual(cpu.mem_read(0x8000+111,1)[0],120)
            call(clock,2,24,100);call(frame,5)                     # Next beat (pulse 24): 210
            self.assertEqual(cpu.mem_read(0x8000+111,1)[0],210)
            return
        if synth=="cr view":
            # #504: Go CR restarts Buddy Grid in Track 3's Note view at the FM-1
            # note's window: MIDI 64 at step 10 -> page 1 (second page), base 63.
            ops=[]
            def serve():
                if cpu.mem_read(0x3f7,1)[0]==0x50:ops.append(host())
            def boot(page_byte,base=63):
                take=bytearray(cpu.mem_read(0x420,64))
                self.assertEqual(bytes(take[:8]),b"CBJQ0001")
                take[12:16]=bytes((0,6,base,page_byte));take[16:64]=bytes(48)
                take[16+10*3:16+11*3]=bytes((64,96,18))   # step 10, E4: in the window
                take[16+3*3:16+4*3]=bytes((40,96,6))      # step 3, E2: outside it
                cpu.mem_write(0x420,bytes(take))
                notices.clear();call(init);call(frame,0);serve()
            status=lambda:tuple(cpu.mem_read(0x3db,3))  # base, page, safe
            boot(1|2<<1|16)                               # page 1, slot 2 (Track 3), running
            self.assertIn(0x77af|(10<<16),notices)        # Track 3 selected on the bridge
            lit,dim=(55,150,215),(8,16,24)
            for i in range(1,4):call(frame,i);serve()
            self.assertEqual(status(),(63,1,3))
            self.assertEqual(pad(18),lit)                 # row 2 = MIDI 64, column 3 = step 11
            self.assertEqual(sum(pad(p)==lit for p in range(32)),1)
            # Running: the window holds through a whole bar (Follow is off), and the
            # playhead column passes over the note.
            for pos in range(96):
                call(clock,2,pos,100);call(frame,10+pos);serve()
                self.assertEqual(status()[:2],(63,1))
                if pos==60:self.assertEqual(pad(18),(165,205,245))
                if pos==60:self.assertEqual(pad(10),(64,78,96))
            self.assertEqual(pad(18),lit)
            # Nothing was written: no note edits or pattern writes, no Save.
            self.assertNotIn(2,ops)
            self.assertFalse([n for n in notices if n&255 in (0xaa,0xab) or n==0x014baf])
            # A held pad is not a safe moment for the next restart.
            call(event,1,0,448);call(frame,200);self.assertEqual(status()[2],0)
            call(event,1,0,0);call(frame,201)
            # Patterns turns Follow back on: the window follows the playhead again.
            call(event,2,13,1);call(event,2,13,0)
            call(clock,2,12,100);call(frame,300);call(frame,301)  # STATUS trails the page by a frame
            self.assertEqual(status()[1],0)
            # Tracks 1-2 are not a Go CR target: the grid boots as usual.
            boot(1|1<<1)
            self.assertEqual(status()[:2],(60,0))
            self.assertNotIn(0x77af|(9<<16),notices)
            return
        if synth=="note jump":
            for i,mark in enumerate(b"JQ71"):
                rows[6][(16+i)*5]=mark
            rows[6][10 * 5 : 10 * 5 + 5] = bytes((72, 1, 100, 7, 0))
            rows[6][(10 + 16) * 5 + 2] = 12
            call(init)
            call(event, 2, 8, 1); call(event, 2, 1, 1); call(event, 2, 8, 0)
            call(frame, 0); host()
            for i in range(1, 13): call(frame, i)
            call(event, 2, 9, 1); call(event, 2, 9, 0)
            call(frame, 13)
            notices.clear()
            call(event, 2, 9, 1); call(event, 2, 9, 0)
            call(frame, 14)
            self.assertIn(0xad | (104 << 8) | (59 << 16), notices)
            self.assertIn(0xad | (105 << 8) | (1 << 16), notices)
            call(event, 2, 8, 1); call(event, 2, 2, 1); call(event, 2, 8, 0)
            call(event, 2, 9, 1); call(event, 2, 9, 0)
            notices.clear()
            call(event, 2, 9, 1); call(event, 2, 9, 0)
            self.assertIn(0xad | (108 << 8) | (1 << 16), notices)
            return
        if synth=="kit":
            call(init);call(frame,0);host();call(frame,1)
            call(event,2,8,1);call(event,2,8,0)
            call(event,2,16,1);call(event,2,16,0)
            call(clock,1,0,100);call(clock,2,12,100)
            call(event,1,20,448)
            self.assertIn(0x0174af,notices)
            call(frame,4);self.assertIn(0x0172af,notices)
            call(event,1,20,0)
            for i in range(20):
                call(frame,5+i)
                if cpu.mem_read(0x3f4,4)[3]==0x50:host()
            self.assertEqual(rows[0][2*5+1],1)
            self.assertEqual(rows[0][2*5+2],96)
            self.assertIn(0x0072af,notices)
            return
        if synth:
            for i,mark in enumerate(b"JQ71"):
                rows[6][(16+i)*5]=mark
            for step,gate in [(0,48),(8,6),(9,6),(10,6),(11,6)]:
                rows[6][step*5:step*5+5]=bytes((72,1,100,7,0))
                rows[6][(step+16)*5+2]=gate
            call(init)
            call(event,2,8,1)
            call(event,2,1,1)
            call(event,2,8,0)
            call(frame,0)
            self.assertEqual(host(),1)
            for i in range(1,13):
                call(frame,i)
            packets=[((v>>8)&127,(v>>16)&127) for v in notices if v&255==0xad]
            start=packets.index((100,1))
            end=packets.index((101,1))
            note_data=packets[start+1:end]
            self.assertEqual([key for key,_ in note_data],list(range(32)))
            self.assertEqual(note_data[:4],[(0,60),(1,48),(2,0),(3,0)])
            call(event,1,24,448)
            call(frame,13)
            self.assertIn(0x6aad,notices)
            call(event,1,24,0)
            call(frame,14)
            self.assertIn(0x7f6aad,notices)
            call(clock,1,0,100)
            for pulse in range(48):
                call(clock,2,pulse,100)
            self.assertEqual([v&255 for v in notices if v&255 in (0x9e,0x8e)],[0x9e])
            call(clock,2,48,100)
            self.assertEqual([v&255 for v in notices if v&255 in (0x9e,0x8e)],[0x9e,0x8e,0x9e])
            return

        call(init)
        call(frame, 0)
        self.assertEqual(host(), 1)
        call(frame, 1)
        self.assertEqual(cpu.mem_read(0x8000+38, 1), bytes([200]))  # kick 1 lit
        call(clock, 1, 0, 100)
        call(clock, 2, 6, 100)
        call(frame, 1)
        self.assertEqual(cpu.mem_read(0x8000+24, 3), bytes([80,90,105]))
        call(clock, 2, 48, 100)
        call(frame, 1)
        self.assertEqual(cpu.mem_read(0x8000+32, 1), bytes([190]))  # follows page 2
        call(event, 2, 13, 1); call(event, 2, 13, 0)  # pin page 2 (View Lock acts on release)
        call(clock, 2, 0, 100)
        call(frame, 1)
        self.assertEqual(cpu.mem_read(0x8000+32, 1), bytes([190]))
        self.assertEqual(cpu.mem_read(0x8000+38, 1), bytes([200]))  # kick 9, no cursor
        call(event, 2, 13, 1); call(event, 2, 13, 0)
        call(frame, 1)
        self.assertEqual(cpu.mem_read(0x8000+45, 1), bytes([190]))  # back to page 1
        original_rows=[bytes(row) for row in rows]
        call(event,2,8,1)  # Sample view
        call(event,2,8,0)
        call(event,2,1,1)  # Jacquard
        call(frame,1)
        tap(8)  # drum pads cannot steal synth focus
        call(clock,2,48,100)
        call(frame,1)
        self.assertEqual([v for v in notices if v&65535!=0x5eaf],[0x015daf,0x0977af,0xa5|(36<<8)|(96<<16),0xa5|(36<<8)])
        self.assertEqual(cpu.mem_read(0x8000+32,1),bytes([210]))
        call(event,2,0,1)
        call(frame,1)
        self.assertEqual([v for v in notices if (v&65535)==0x77af][-1],0x0177af)
        self.assertEqual(cpu.mem_read(0x8000+45,1),bytes([210]))
        self.assertEqual(rows,original_rows)
        call(event,2,9,1)
        call(clock,2,0,100)
        call(frame,1)
        notices.clear()
        call(clock, 3, 0, 100)
        call(frame, 1)
        self.assertEqual(cpu.mem_read(0x8000+38, 1), bytes([200]))
        baseline = bytes(rows[0])
        self.assertEqual(notices,[])  # transport and page changes cannot select a drum
        tap(6)  # kick 7, page 1
        call(frame, 2)
        self.assertEqual(notices,[0x0177af])
        self.assertEqual(host(), 1)
        call(frame, 3)
        self.assertEqual(host(), 2)
        call(frame, 4)
        expected = bytearray(baseline)
        expected[30:35] = bytes([72, 1, 96, 7, 0])
        self.assertEqual(rows[0], expected)
        tap(5)
        call(frame, 5)
        self.assertEqual(host(), 1)
        call(frame, 6)
        call(event, 2, 25, 1)
        self.assertEqual(call(frame, 7), 1)  # Save waits for in-flight write
        self.assertEqual(host(3), 2)  # conflicting edit
        self.assertEqual(call(frame, 8), 1)  # keep the panel up to show the failed edit
        self.assertNotIn(0x014baf,notices)
        self.assertEqual(rows[0], expected)
        call(event, 2, 25, 1)
        self.assertEqual(call(frame, 9), 0)
        self.assertEqual(notices.count(0x014baf),1)


if __name__ == '__main__':
    unittest.main()
