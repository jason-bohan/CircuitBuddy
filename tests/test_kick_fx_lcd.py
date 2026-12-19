"""Native Kit FX evidence from actual host framebuffer captures."""
from pathlib import Path
import math
import subprocess
import wave
import sys
import tempfile
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_chord_engine import tone_energy
from test_fm1_mvp import HOST
from test_fm1_kit_host import hit_pkt, load_slot, sine_pcm, sysex

STAGE = (8, 50, 232, 155)


def capture(folder):
    folder = Path(folder)
    name = b"Kick"
    # Same selection and sample-editor metadata that the bridge sends.
    editor = sysex(52, 0, 37, 0, 127, len(name), *name, *([0] * 200), 1)
    clip = sine_pcm(4096, 105)
    script = [
        "wait 80", sysex(55, 1), "expect kit_pack 1",
        *load_slot(1, 37, clip), *load_slot(1, 38, clip),
        sysex(65, 0, 1), editor, "tap FX", "wait 30",
        "expect cb_track_fx 9", "shot waiting.png",
        hit_pkt(1, 38), "wait 18", "expect kit_active 1", "shot other.png",
        "wait 110", "expect kit_active 0",
        hit_pkt(1, 36), "wait 18", "expect kit_active 0", "shot missing.png",
        hit_pkt(1, 37, 127, 0, 127, 0), "wait 17", "expect kit_active 1", "shot dry.png",
        "wait 600", "expect kit_active 0", "shot idle.png",
        hit_pkt(1, 37, 127, 0, 127, 0), "wait 17", "shot flare.png",
        "wait 124", "shot tail.png", "wait 500", "shot settled.png",
        hit_pkt(1, 37, 127, 0, 127, 112), "wait 17", "shot drive.png",
        "wait 600",
        hit_pkt(1, 37, 127, 0, 44, 112), "wait 17", "shot lowpass.png",
        sysex(65, 1, 2), "wait 20", "expect cb_track_fx 0", "expect cb_page 0",
        "tap FX", "wait 20", "expect cb_track_fx 0", "expect cb_page 1", "shot wts-fx.png",
        "expect xruns 0",
    ]
    path = folder / "kick-fx.txt"
    path.write_text("\n".join(script) + "\n")
    out = subprocess.run([str(HOST), str(path), str(folder)], cwd=folder,
                         capture_output=True, text=True, check=False)
    return out


@unittest.skipUnless(HOST.is_file(), "build the FM-1 host first")
class KickFxLcd(unittest.TestCase):
    def test_only_selected_resident_sample_animates_and_wts_stays_separate(self):
        with tempfile.TemporaryDirectory() as folder:
            folder = Path(folder)
            out = capture(folder)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            def frame(name):
                image = Image.open(folder / (name + ".png")).convert("RGB")
                self.assertEqual(image.size, (240, 240))
                return image
            def stage(name):
                return frame(name).crop(STAGE).tobytes()
            self.assertEqual(frame("waiting").tobytes(), frame("other").tobytes())
            self.assertEqual(frame("waiting").tobytes(), frame("missing").tobytes())
            self.assertEqual(stage("idle"), stage("settled"))
            self.assertEqual(len({stage(n) for n in ("idle", "flare", "tail")}), 3)
            self.assertEqual(stage("dry"), stage("flare"))
            self.assertNotEqual(stage("dry"), stage("drive"))
            self.assertNotEqual(stage("drive"), stage("lowpass"))
            self.assertNotEqual(stage("flare"), stage("wts-fx"))


    def test_four_encoders_change_real_local_audition_not_the_performance_hit(self):
        name = b"Kick"
        editor = sysex(52, 0, 37, 0, 127, len(name), *name, *([0] * 200), 1)
        clip = [round(1800 * math.sin(2*math.pi*150*i/44100) +
                      1200 * math.sin(2*math.pi*6200*i/44100)) for i in range(4096)]
        def audio(label, trigger="tap SEL"):
            return [f"wav {label}.wav", trigger, "wait 150", "wavstop", f"shot {label}.png"]
        script = ["wait 60", sysex(55, 1), *load_slot(1, 37, clip), *load_slot(1, 38, clip),
                  sysex(65, 0, 1), editor, "tap FX", "wait 30", "expect cb_track_fx 9",
                  *audio("plain"), "spin K1 100", *audio("drive"), "spin K1 -100",
                  "spin K2 38", *audio("highpass"), "spin K2 -38",
                  "spin K3 -90", *audio("lowpass"), "spin K3 90",
                  "spin K1 100", *audio("driveunity"), "spin K4 -63", *audio("trim"),
                  "spin K4 -64", *audio("mute"),
                  *audio("performance", hit_pkt(1, 37)),
                  *audio("neighbor", hit_pkt(1, 38)),
                  "expect kit_active 0", "expect xruns 0"]
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            script_path=folder/"turns.txt"
            script_path.write_text("\n".join(script)+"\n")
            out=subprocess.run([str(HOST), str(script_path), str(folder)], cwd=folder,
                               capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stdout+out.stderr)
            def pcm(label):
                import array
                with wave.open(str(folder/(label+".wav")), "rb") as f:
                    samples=array.array("h", f.readframes(f.getnframes()))[::2]
                first=next(i for i,v in enumerate(samples) if abs(v)>3)
                return samples[first+220:first+3200]
            def energy(label, freq):
                return tone_energy(pcm(label), 44100, freq)
            self.assertGreater(energy("drive", 150), 1.8*energy("plain", 150))
            self.assertLess(energy("highpass", 150), .5*energy("plain", 150))
            self.assertGreater(energy("highpass", 6200), .7*energy("plain", 6200))
            self.assertLess(energy("lowpass", 6200), .4*energy("plain", 6200))
            self.assertGreater(energy("lowpass", 150), .8*energy("plain", 150))
            self.assertAlmostEqual(energy("trim", 150)/energy("driveunity", 150),64/127,delta=.03)
            self.assertAlmostEqual(energy("trim", 6200)/energy("driveunity", 6200),64/127,delta=.03)
            with wave.open(str(folder/"mute.wav"),"rb") as f:
                self.assertFalse(any(f.readframes(f.getnframes())))
            self.assertEqual(pcm("performance"), pcm("neighbor"))
            self.assertGreater(energy("performance", 6200), energy("lowpass", 6200))
