"""M3 software: audio block budget with the full rig (docs/WORK_SPLIT.md "Audio budget (M3 software)").

tests/firmware/audio_budget.c is built with the host simulator's own command line (-O2 -ffp-contract=off, the
device's float model) and runs the real firmware's app_render with every engine sounding at once, the
panel's full repaints, and the cross-engine voice budget (firmware/voice-budget.h). tests/firmware/kit_budget.c
runs the Rhythm kit mixer (rhythm-companion/drum-engine.c) with eight long tails.

Host timing is not device timing. The checks that decide pass or fail are the deterministic ones: what
the budget lets sound, what it steals, and that a steal fades instead of cutting. The timings are
printed as the table for the doc, with a loose check that the cost model still follows them.
"""
import json
import os
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEVICE_HZ = 360e6                    # plat_cpu_khz(): the FM-1's stock clock
FRAME_BUDGET_NS = 1e9 / 44100        # APP_BLOCK frames at 44.1 kHz: the render's deadline, per frame
DEVICE_CYCLES_FRAME = DEVICE_HZ / 44100
PLANNING = 2.0                       # device cycles per host cycle assumed by VB_BUDGET (voice-budget.h)


def host_command(folder):
    """The host simulator's compile command, as build.py runs it (CC wrapped to record its arguments)."""
    log = folder / "cc-args"
    wrapper = folder / "cc"
    wrapper.write_text(f'#!/bin/sh\nfor a in "$@"; do printf "%s\\n" "$a"; done > "{log}"\nexec cc "$@"\n')
    wrapper.chmod(wrapper.stat().st_mode | stat.S_IEXEC)
    subprocess.run(["python3", str(ROOT / "platform/fm1-base/tools/build.py"), "firmware", "--host"], cwd=ROOT,
                   env=dict(os.environ, CC=str(wrapper)), check=True, capture_output=True)
    args = log.read_text().splitlines()
    assert any(a.endswith("plat_host.c") for a in args), "the recorded command is the host simulator's"
    return args


def bench(folder):
    args = host_command(folder)
    out = args.index("-o")
    host = next(a for a in args if a.endswith("plat_host.c"))
    exe = folder / "audio_budget"
    cmd = [a for i, a in enumerate(args) if i not in (out, out + 1) and a != host and a != "-lm"]
    subprocess.run(["cc", *cmd, f"-I{Path(host).parent}", str(ROOT / "tests/firmware/audio_budget.c"), "-lm", "-o", str(exe)],
                   check=True, capture_output=True)
    kit = folder / "kit_budget"
    subprocess.run(["cc", "-std=c11", "-O2", "-ffp-contract=off", "-Wall", "-Wextra", "-Werror",
                    str(ROOT / "tests/firmware/kit_budget.c"), "-o", str(kit)], check=True)
    return (json.loads(subprocess.run([str(exe)], capture_output=True, check=True, text=True).stdout),
            json.loads(subprocess.run([str(kit)], capture_output=True, check=True, text=True).stdout))


def share(ns):
    return 100.0 * ns / FRAME_BUDGET_NS


def report(fm, kit):
    print("\nFM-1 render, 256-frame block at 44.1 kHz: budget 22,676 ns/frame; VB_BUDGET", fm["budget"])
    print(f"{'scenario':28} {'voices':>6} {'cost':>5} {'steal':>5} {'mean ns/fr':>10} {'worst ns/fr':>11} "
          f"{'host %':>7} {'worst cyc/fr':>12} {'device floor %':>14} {'device plan %':>13}")
    for name, s in fm["scenarios"].items():
        floor = 100.0 * s["worst_cycles_frame"] / DEVICE_CYCLES_FRAME
        print(f"{name:28} {s['voices']:6} {s['cost']:5} {s['steals']:5} {s['mean_ns_frame']:10.1f} "
              f"{s['worst_ns_frame']:11.1f} {share(s['worst_ns_frame']):7.2f} {s['worst_cycles_frame']:12.0f} "
              f"{floor:14.1f} {floor * PLANNING:13.1f}")
    print("steal:", json.dumps(fm["steal"]))
    clock = fm["redraw_cycles_per_ns"]
    for name, r in fm["redraw"].items():
        floor = 100.0 * r["best_ns"] * clock / DEVICE_HZ / 0.016      # share of a 16 ms UI frame
        print(f"full repaint {name:10} {r['best_ns'] / 1000:6.1f} us host, device floor {floor:4.1f} % "
              f"plan {floor * PLANNING:4.1f} % of a 16 ms frame")
    print("\nRhythm kit mixer, 32-frame block at 48 kHz: budget 20,833 ns/frame")
    for name, s in kit["scenarios"].items():
        print(f"{name:28} {s['voices']:6} mean {s['mean_ns_frame']:.1f} worst {s['worst_ns_frame']:.1f} ns/frame "
              f"({100 * s['worst_ns_frame'] / kit['budget_ns_frame']:.3f} %), worst {s['worst_cycles_frame']:.0f} cycles/frame")


class AudioBudget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder:
            cls.fm, cls.kit = bench(Path(folder))
        report(cls.fm, cls.kit)
        cls.s = cls.fm["scenarios"]

    def test_block_size_and_rate_come_from_the_firmware(self):
        self.assertEqual(self.fm["block"], 256)           # firmware/app.h APP_BLOCK
        self.assertEqual(self.fm["rate"], 44100)
        self.assertEqual(self.kit["block"], 32)           # the Arrhythmia engine's block
        self.assertEqual(self.kit["voices_max"], 8)       # KIT_VOICES

    def test_the_m3_rig_fits_and_nothing_is_stolen(self):
        # WTS (8), Bass Poly 4, FM 6, Chord 12 (three Maj7 roots), Organ 8: every voice sounds.
        rig = self.s["full_rig"]
        self.assertEqual(rig["voices"], 8 + 4 + 6 + 12 + 8)
        self.assertEqual(rig["steals"], 0)
        self.assertLessEqual(rig["cost"], self.fm["budget"])
        for name in ("full_rig_7_takes", "rig_organ_2_lanes", "rig_organ_4_lanes"):
            self.assertEqual(self.s[name]["steals"], 0, name)

    def test_what_exceeds_the_budget_is_capped(self):
        for name in ("rig_organ_7_lanes", "rig_wts_6_lanes", "everything"):
            wanted, capped = self.s[name + "_uncapped"], self.s[name]
            self.assertGreater(wanted["cost"], self.fm["budget"], f"{name} asks for more than the budget")
            self.assertGreater(capped["steals"], 0, name)
            self.assertLessEqual(capped["cost"], self.fm["budget"], f"{name} held under the budget")
            self.assertLess(capped["voices"], wanted["voices"], name)
        self.assertLess(self.s["everything"]["mean_cycles_frame"], self.s["everything_uncapped"]["mean_cycles_frame"])

    def test_a_steal_takes_the_oldest_and_fades_through_the_release(self):
        push = self.fm["steal"]["push"]
        self.assertEqual(push["steals_before"], 0, "the seven Organ lanes alone fit")
        self.assertGreater(push["cost_wanted"], push["budget"])
        self.assertGreater(push["stolen"], 0)
        self.assertEqual(push["stolen_cut"], 0, "no stolen voice drops to silence at once")
        self.assertEqual(push["stolen_fading"], push["stolen"])
        self.assertLessEqual(push["worst_fall_per_frame"], push["release_per_frame"] * 1.001,
                             "a stolen voice falls no faster than the Organ's own release")
        self.assertLessEqual(push["fade_ms"], 18 + 2 * 5.81, "gone within the 18 ms release, to the block")
        self.assertEqual(push["newest_held"], 48, "every new note sounds: the oldest gave way")
        self.assertEqual(push["steals_after"], push["stolen"], "a fading steal is not stolen again")
        self.assertLessEqual(push["cost_after"], push["budget"])

    def test_unison_yields_before_stealing_backing(self):
        cases = self.fm["unison"]
        for stage, pairs, assigned in [
            ("bypass", 0, 17), ("constrained", 7, 17), ("no_headroom", 0, 17),
            ("recovered", 8, 0), ("bypass_again", 0, 0),
        ]:
            with self.subTest(stage=stage):
                state = cases[stage]
                self.assertEqual(state["steals"], 0)
                self.assertEqual(state["organ"], 40)
                self.assertEqual(state["assigned"], assigned)
                self.assertEqual(state["pairs"], pairs)
                self.assertLessEqual(state["cost"], self.fm["budget"])
        self.assertEqual(cases["no_headroom"]["cost"], cases["bypass"]["cost"])

    def test_a_steal_does_not_click(self):
        click = self.fm["steal"]["click"]
        self.assertEqual(click["reference_steals"], 0)
        self.assertEqual(click["stolen"], click["trials"])
        self.assertLess(click["cut_step"], click["voice_peak"] * 1.01)
        self.assertGreater(click["cut_step"], 0.25 * click["voice_peak"], "the cut is audible as a step")
        self.assertLess(click["steal_step"], 0.1 * click["cut_step"], "the steal's step is a tenth of a cut's")

    def test_the_cost_model_follows_the_measured_render(self):
        # Loose on purpose (host noise): a weight that has gone stale by 2x fails here.
        for name, s in self.s.items():
            if s["capped"] and s["cost"] >= 250:
                self.assertLess(s["mean_cycles_frame"], 2.0 * s["cost"], name)
                self.assertGreater(s["mean_cycles_frame"], 0.5 * s["cost"], name)

    def test_panel_repaints_are_timed(self):
        self.assertEqual(len(self.fm["redraw"]), 10)
        self.assertTrue(all(v["best_ns"] > 0 for v in self.fm["redraw"].values()))

    def test_the_kit_mixer_holds_eight_tails_far_inside_its_block(self):
        k = self.kit["scenarios"]
        self.assertEqual(k["kit_8_tails"]["voices"], 8)
        self.assertEqual(k["kit_8_tails_filtered"]["voices"], 8)
        for s in k.values():
            self.assertLess(s["worst_ns_frame"], 0.01 * self.kit["budget_ns_frame"])


if __name__ == "__main__":
    unittest.main()
