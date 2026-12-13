"""Stereo PCM and the physical mixer's rendered peak bars."""
import subprocess
import tempfile
import unittest
from pathlib import Path

from PIL import Image
from test_chord_engine import sysex
from test_fm1_mvp import HOST


class OutputMeter(unittest.TestCase):
    def test_short_peak_either_polarity_and_decay(self):
        source = """
#include "output-meter.h"
#include <assert.h>
int main(void) {
    int32_t pcm[512]={0};
    pcm[20]=-4194304;
    pcm[511]=2097152;
    meter_enabled=1;
    meter_capture(pcm,256);
    assert((meter_stereo&65535u)==16384 && (meter_stereo>>16)==8192);
    pcm[20]=pcm[511]=0;
    meter_capture(pcm,256);
    assert((meter_stereo&65535u)<16384 && (meter_stereo&65535u)>15500);
    pcm[1]=-8388608;
    meter_capture(pcm,256);
    assert((meter_stereo>>16)==32768);
    meter_enabled=0;
    meter_capture(pcm,256);
    assert(meter_stereo==0);
    meter_enabled=1;
    pcm[1]=0;
    meter_capture(pcm,256);
    assert(meter_stereo==0);
}
"""
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder) / "meter"
            subprocess.run(["cc", "-std=c11", "-Werror", "-Wall", "-Wextra",
                            "-I", str(Path(__file__).resolve().parents[1] / "firmware"),
                            "-x", "c", "-", "-o", str(exe)], input=source, text=True, check=True)
            subprocess.run([str(exe)], check=True)

    def test_mixer_measures_playing_audio_after_trim(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            script = ["wait 100", sysex(87, *([2, 1, 1] * 8)), sysex(107, 1),
                      "wait 120", "shot quiet.png", "key 9 down", "wait 200",
                      "shot live.png", "spin K2 -110", "wait 1800", "shot muted.png",
                      "spin K2 110", "wait 200", "shot restored.png", "key 9 up"]
            scene = path / "test.txt"
            scene.write_text("\n".join(script))
            subprocess.run([str(HOST), str(scene), folder], cwd=folder, check=True)
            def bars(name):
                with Image.open(path / (name + ".png")) as frame:
                    pixels = frame.convert("RGB")
                    return [[pixels.getpixel((148+7*col,31+row*9)) for col in range(11)]
                            for row in range(2)]
            quiet = bars("quiet")
            self.assertEqual(quiet, bars("muted"))
            for other in ["live", "restored"]:
                for before, after in zip(quiet,bars(other)):
                    self.assertGreaterEqual(sum(a!=b for a,b in zip(before,after)), 3)
