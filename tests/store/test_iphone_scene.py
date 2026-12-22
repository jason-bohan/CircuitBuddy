import subprocess
import tempfile
import math
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "ios/CircuitBuddyDisplay"
STREAMS = ROOT / "design/second-screen"


def msg(cmd, *payload):
    return bytes([240, 125, 70, 83, cmd, *payload, 247])


class IPhoneScene(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.exe = Path(cls.tmp.name) / "scene"
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", "-I", str(APP),
                        *map(str, APP.glob("*.c")), str(ROOT / "tests/firmware/iphone_scene_dump.c"),
                        "-lm", "-o", str(cls.exe)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def draw(self, stream, *args):
        return subprocess.check_output([self.exe, *args], input=stream).decode()

    @staticmethod
    def drawn(scene):
        return int(scene.rsplit("drawn ", 1)[1])

    def test_recorded_views_and_status(self):
        for name, title in [("sample-editor", "SAMPLE"), ("phrase", "TRACK 4"), ("kit", "RHYTHM"), ("song", "SONG")]:
            with self.subTest(name=name):
                data = (STREAMS / f"scenario-{name}.syx").read_bytes()
                args = ["song"] if name == "song" else []
                scene = self.draw(data + msg(0x15, 0, 2, 0, 0, 0), *args)
                self.assertIn(" " + title + "\n", scene)
                self.assertIn("FM-1  0%   ·   2 dropouts", scene)
                if name == "kit":
                    headers = [line.split(maxsplit=6) for line in scene.splitlines()
                               if line.startswith("text ") and line.split()[2]=="12.00"]
                    self.assertEqual([h[6] for h in headers],["RHYTHM","·  KIT","BUDDY BACKBEAT","TRACK 1"])
                    project,track = headers[-2:]
                    self.assertEqual(float(project[1])+float(project[3]),788)
                    self.assertEqual(float(track[1])+float(track[3])+20,float(project[1]))
                    self.assertEqual(scene.count("176.00 118.00"), 8)
                if name == "song":
                    self.assertIn(" Resample\n", scene)
                    self.assertIn(" Empty\n", scene)
                if name == "phrase":
                    self.assertIn("REC OVERDUB", scene)
                    self.assertIn("BAR 3 / 8", scene)

    def test_optional_rhythm_wave_timing_in_native_footer(self):
        base = msg(16, 1, 0) + msg(17, 8, 1, 1, 1, 0)
        legacy = msg(21, 46, 5, 0, 0, 0)
        pending = msg(21, 46, 5, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0)
        complete = msg(21, 46, 5, 0, 0, 0, 2, 39, 7, 0, 0, 3, 0)
        incomplete = msg(21, 46, 5, 0, 0, 0, 3, 0, 0, 0, 0, 0, 0)
        scene = self.draw(base + pending)
        self.assertIn("Rhythm WAV read in progress", scene)
        scene = self.draw(base + complete)
        self.assertIn("Rhythm WAV 935 ms · FM-1 misses +3", scene)
        self.assertIn("Hold a key: plays In to Out", scene)
        self.assertIn("FM-1  46%   ·   5 dropouts", scene)
        saturated = msg(21, 46, 5, 0, 0, 0, 2, 127, 127, 127, 127, 127, 127)
        self.assertIn("Rhythm WAV ≥268435455 ms · FM-1 misses ≥16383", self.draw(base + saturated))
        scene = self.draw(base + complete + incomplete)
        self.assertIn("Rhythm WAV read incomplete", scene)
        self.assertNotIn("935 ms", scene)
        for tail in (legacy, msg(21, 46, 5, 0, 0, 0, 9, 0, 0, 0, 0, 0, 0)):
            self.assertNotIn("Rhythm WAV", self.draw(base + complete + tail))

    def test_song_rack_formant_follows_buddy_slot(self):
        rack = [1, 2, 1, 2, 2, 1, 0, 0, 0, 8, 4, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, 7, 1, 1]
        stream = msg(0x10, 1, 0) + msg(0x31, *rack)

        def labels(data):
            return [line.split(maxsplit=6)[6] for line in self.draw(data, "song").splitlines()
                    if line.startswith("text 86.00 ")]

        self.assertEqual(labels(stream), ["Drum kit", "WTS", "Empty", "Formant", "Empty", "Empty", "Empty", "Organ"])
        rack[9:12], rack[21:24] = [0, 0, 0], [8, 4, 3]
        self.assertEqual(labels(stream + msg(0x31, *rack)),
                         ["Drum kit", "WTS", "Empty", "Empty", "Empty", "Empty", "Empty", "Formant"])

    def test_kit_scene_envelopes_labels_and_reassignment(self):
        stream = msg(16,1,0)+msg(17,11,1,1,1,0)+msg(50,1,0,2,*range(8))
        for pad in range(8):
            stream += msg(52,pad,*f"Sound {pad+1}.wav".encode()) + msg(51,pad,*([pad,127-pad]*16))
        scene = self.draw(stream)
        self.assertEqual(scene.count("poly "),8)
        for pad in range(8):
            x,y=56+pad%4*188,56+pad//4*130
            self.assertIn(f"text {x+12:.2f} {y+94:.2f} 152.00 13.00",scene)
            self.assertIn(f" Sound {pad+1}.wav\n",scene)
        self.assertIn("poly 000000 106.00 86.41",scene)   # held waveform in black
        self.assertIn("box 432.00 56.00 176.00 118.00 10.00 f0f4f6",scene)
        self.assertEqual(scene,self.draw(stream+msg(51,8,*([0,127]*16))+msg(51,0,*([96,12]*16))+msg(52,8,65)))
        fresh=self.draw(stream+msg(17,11,1,1,2,0)+msg(52,7,*b"Empty"))
        self.assertNotIn("poly ",fresh);self.assertNotIn("Sound 8.wav",fresh);self.assertIn(" Empty\n",fresh)

    def test_zoom_cursor_and_late_hello(self):
        mirror = msg(1, 0, 0, 0, 0, 3, 1, 2, 3)
        self.assertEqual(self.draw(mirror), "pixels 3\n")
        stream = mirror + (STREAMS / "scenario-sample-editor.syx").read_bytes()
        stream += msg(0x24, 0, 8, 0, 24) + msg(0x21, 0, 30, 99) + msg(0x22, 0, 16)
        scene = self.draw(stream)
        self.assertIn(" ZOOM\n", scene)
        self.assertIn("box 422.00 78.00 2.00 180.00", scene)
        self.assertNotIn("box 422.00 78.00 2.00 180.00", self.draw(stream + msg(0x22, 0, 32)))
        self.assertIn(" SONG\n", self.draw(stream, "song"))

    def test_wts_scan_draws_interpolated_firmware_frames(self):
        page=msg(16,1,0)+msg(17,0,2,2,1,0)
        def draw_scan(scan):
            return self.draw(page+msg(22,scan,3,70,0,0,0,0))
        def points(line):
            return list(map(float,line.split()[3:]))
        for scan in (0,64,127):
            scene=draw_scan(scan)
            self.assertIn(" CHORUS I+II",scene)
            self.assertIn("K2  Scan",scene)
            traces=[points(line) for line in scene.splitlines() if line.startswith("line ")]
            self.assertEqual([len(t) for t in traces],[256]*9)
            pos=scan*7/127
            lo=int(pos)
            a,b=traces[7-lo],traces[7-min(7,lo+1)]
            for p,x,y in zip(traces[-1],a,b):
                self.assertAlmostEqual(p,x+(y-x)*(pos-lo),delta=0.02)
        self.assertIn(" TRACK 2\n",self.draw(page))
        self.assertIn(" SONG\n",self.draw(page+msg(22,64,3,70,0,0,0,0),"song"))

    def test_bass_filter_and_arp_follow_engine_and_transport(self):
        page=msg(16,1,0)+msg(17,13,3,4,1,0)
        def draw(cut,q,poly,arp,playing=1):
            return self.draw(page+msg(22,9,1,70,cut,q,poly,arp)+msg(20,playing,1,5,0,0,0,0))
        off=draw(0,0,0,0)
        on=draw(127,127,1,3)
        self.assertIn("ARP OFF",off)
        self.assertIn("ARP UP/DOWN",on)
        self.assertIn("SEL for Poly",off)
        self.assertIn("K2  Resonance",on)
        self.assertIn("K1  Cutoff",on)
        def curve(scene):
            return next(line for line in scene.splitlines() if line.startswith("line "))
        self.assertNotEqual(curve(off),curve(draw(127,0,0,0)))
        self.assertNotEqual(curve(on),curve(draw(127,0,1,3)))
        def lane(scene):
            return [line.split() for line in scene.splitlines() if line.startswith("box ") and line.split()[4]=="4.00" and float(line.split()[2])>=250 and float(line.split()[2])<300]
        steps=lane(on)
        self.assertEqual(len(steps),16)
        self.assertEqual([float(s[2]) for s in steps[:6]],[278,272,266,260,266,272])
        self.assertEqual([i for i,s in enumerate(steps) if s[-1]=="f0f4f6"],[5])
        self.assertFalse(any(s[-1]=="f0f4f6" for s in lane(draw(127,127,1,3,0))))
        self.assertIn(" TRACK 3\n",self.draw(page))

    def test_bass_303_scene_draws_preset_envelope_accent_and_voice(self):
        page = msg(16, 1, 0) + msg(17, 13, 3, 4, 1, 0)
        # ENGINE: WTS, Bass cutoff/resonance/poly/arp, Chord, FM, Organ (unused), then the 303 fields.
        def engine(cut=62, q=38, envmod=80, decay=52, accent=96, drive=24, wave=0, slide=64, preset=0, extra=True):
            tail = [0, 0, envmod, decay, accent, drive, wave, slide, preset] if extra else []
            return msg(0x16, 9, 1, 70, cut, q, 0, 1, 0, 0, 0, 0, 0, 0, 0, 0, *tail)
        def lines(scene):
            return [list(map(float, line.split()[3:])) for line in scene.splitlines() if line.startswith("line ")]
        acid = self.draw(page + engine())
        for label in ["BASS", "Classic Acid", "MONO", "POLY 4", "ACCENT", "DRIVE", "96", "24", "FILTER  ·  24 dB/OCT",
                      "DECAY  513 ms", "WAVE  SAW", "SLIDE  34 ms", "K1  Cutoff", "K2  Resonance", "ARP"]:
            self.assertIn(" " + label + "\n", acid)
        # Curves: filter at rest, its envelope peak, accented and normal envelopes, the wave, the glide.
        self.assertEqual([len(t) // 2 for t in lines(acid)], [160, 160, 60, 60, 128, 40])
        rest = lines(acid)[0]
        xs, ys = rest[0::2], rest[1::2]
        self.assertTrue(all(56 <= x <= 386 for x in xs) and all(128 <= y <= 216 for y in ys))
        self.assertAlmostEqual(ys[0], 128 + 18 * 88 / 72, delta=0.3)     # about 0 dB in the bass: no thinning
        # Four poles: two octaves past the knee the response is about 48 dB down from the passband.
        flat = lines(self.draw(page + engine(q=0)))[0]
        fc = 60 * (4000 / 60) ** (62 / 127)
        index = lambda f: round(math.log2(f / 20) / 9.6 * 159)
        drop = (flat[2 * index(4 * fc) + 1] - flat[2 * index(fc / 8) + 1]) * 72 / 88
        self.assertAlmostEqual(drop, 48, delta=2.5)
        # Env mod 0: a flat envelope on the floor, no envelope-peak curve; accent 0: no accented curve.
        still = self.draw(page + engine(envmod=0, accent=0, preset=16))
        self.assertIn(" Custom\n", still)
        self.assertEqual([len(t) // 2 for t in lines(still)], [160, 60, 128, 40])
        self.assertTrue(all(y == 218 for y in lines(still)[1][1::2]))
        # Longer decay holds the envelope up; accent bars and meter widths follow the values.
        long = self.draw(page + engine(decay=127, accent=127, drive=127, wave=127, slide=127, preset=4))
        for label in ["Screamer", "DECAY  1997 ms", "WAVE  SQUARE", "SLIDE  192 ms", "127"]:
            self.assertIn(" " + label + "\n", long)
        self.assertLess(lines(long)[3][61], lines(acid)[3][61])         # normal envelope at 0.75 s
        self.assertIn("box 340.00 70.00 110.00 5.00 2.00 f0c878", long)  # full accent meter
        self.assertIn("box 470.00 70.00 110.00 5.00 2.00 86e3c1", long)  # full drive meter
        mixed = self.draw(page + engine(wave=64))
        self.assertIn(" WAVE  50% SQUARE\n", mixed)
        wave = lines(mixed)[4][1::2]
        self.assertAlmostEqual(wave[0], 150 - 20, delta=0.01)            # saw and square both start high
        self.assertAlmostEqual(wave[40], 150 - 20 * (0.5 * (1 - 2 * (80 / 127 % 1)) + 0.5 * -1), delta=0.2)
        # Out-of-range preset or an older ENGINE: the legacy view, filter across the stage.
        for stream in [engine(preset=17), engine(extra=False)]:
            old = self.draw(page + stream)
            self.assertIn(" Bass\n", old)
            self.assertNotIn("ACCENT", old)
            self.assertNotIn("DECAY", old)
            self.assertEqual([len(t) // 2 for t in lines(old)], [160])
            self.assertTrue(max(lines(old)[0][0::2]) > 770)
        # The arp lane and its playhead stay where they were.
        lane = [line for line in acid.splitlines() if line.startswith("box ") and line.split()[4] == "4.00"
                and 250 <= float(line.split()[2]) < 300]
        self.assertEqual(len(lane), 16)

    def test_chord_scene_draws_chord_keyboard_and_knobs(self):
        page = msg(16, 1, 0) + msg(17, 14, 1, 5, 0, 0)
        # ENGINE: scan, chorus, tone, cutoff, resonance, poly, arp, quality, voicing, strum, root, then FM.
        major = msg(0x16, 64, 0, 64, 64, 0, 0, 0, 0, 1, 0, 60, 0, 0, 0, 0)
        scene = self.draw(page + major)
        self.assertIn(" CHORD\n", scene)
        self.assertIn(" C Maj\n", scene)
        self.assertIn("STRUM OFF", scene)
        self.assertIn("K1  Quality\n", scene)
        self.assertIn("K2  Voicing\n", scene)
        self.assertIn(" Open\n", scene)
        self.assertEqual(len([line for line in scene.splitlines()
                              if line.startswith("box ") and line.endswith(" 87d5fb")]), 3)  # C4, G4, E5 lit
        self.assertEqual(scene.count(" 12.00 12.00 6.00 000000"), 1)  # the held root marked on a white key
        self.assertGreater(self.drawn(scene), 40)
        sharp = self.draw(page + msg(0x16, 64, 0, 64, 64, 0, 0, 0, 0, 0, 0, 61, 0, 0, 0, 0))
        self.assertIn(" C# Maj\n", sharp)
        self.assertEqual(sharp.count(" 12.00 12.00 6.00 000000")
                         + sharp.count(" 10.00 10.00 5.00 000000"), 1)  # the root mark follows a black key too
        loose = self.draw(page + msg(0x16, 64, 0, 64, 64, 0, 0, 0, 9, 3, 3, 0, 0, 0, 0, 0))
        self.assertIn(" Add9\n", loose)
        self.assertIn("808c94 C Add9\n", loose)                  # nothing held: the name and "Hold a key" are grey
        self.assertIn(" Hold a key\n", loose)
        self.assertIn("STRUM SLOW DOWN", loose)
        self.assertIn(" PHRASE\n", self.draw(page))              # no Chord fields: the phrase view stays

    def test_fm_scene_draws_operators_trace_and_decay(self):
        page = msg(16, 1, 0) + msg(17, 15, 1, 6, 0, 0)
        for ratio, name in enumerate(["1/2", "1", "3/2", "2", "3", "4", "5", "7"]):
            scene = self.draw(page + msg(0x16, 64, 0, 64, 64, 0, 0, 0, 0, 0, 0, 0, ratio, 90, 40, 60))
            self.assertIn(" FM\n", scene)
            self.assertIn(f" Ratio {name}\n", scene)
        scene = self.draw(page + msg(0x16, 64, 0, 64, 64, 0, 0, 0, 0, 0, 0, 0, 2, 90, 40, 60))
        self.assertIn(" Depth 90\n", scene)
        self.assertIn("FEEDBACK 40", scene)
        self.assertIn(" MOD\n", scene)
        self.assertIn("CARRIER\n", scene)
        self.assertIn("×3/2\n", scene)
        self.assertIn("K1  Ratio\n", scene)
        self.assertIn("K2  Depth\n", scene)
        self.assertIn("ENV  Decay\n", scene)
        self.assertIn("arc 152.00 158.00 18.00 -1.57 1.57 f0c878", scene)  # the modulator's feedback loop
        lines = [line for line in scene.splitlines() if line.startswith("line ")]
        self.assertEqual([len(line.split()) - 3 for line in lines], [400, 122])  # 200 carrier points, 61 decay
        bent = list(map(float, lines[0].split()[3:]))[1::2]          # the y of each of the 200 points
        self.assertTrue(all(126 <= value <= 284 for value in bent))  # inside the panel, reaching ±1
        self.assertGreater(self.drawn(scene), 30)
        quiet = self.draw(page + msg(0x16, 64, 0, 64, 64, 0, 0, 0, 0, 0, 0, 0, 2, 0, 0, 60))
        self.assertIn(" Pure sine\n", quiet)
        self.assertNotIn("arc 152.00", quiet)                    # no feedback, no loop
        flat = next(line for line in quiet.splitlines() if line.startswith("line "))
        sine = list(map(float, flat.split()[3:]))[1::2]
        for i in (0, 49, 99, 149, 199):                          # depth 0 is one sine over two cycles
            self.assertAlmostEqual(sine[i], 205 - 79 * math.sin(2 * math.pi * i / 199 * 2), delta=0.02)
        self.assertNotEqual(bent, sine)                          # depth bends the carrier
        self.assertIn(" PHRASE\n", self.draw(page))              # no FM fields: the phrase view stays

