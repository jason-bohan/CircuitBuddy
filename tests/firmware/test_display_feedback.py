"""Replay display controls with constrained MIDI send space; no device required."""
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def run_harness(source, name):
    inc = ["platform/fm1-base/" + part for part in ("device", "include", "lib")]
    inc += ["firmware", "firmware/build/gen", "ios/CircuitBuddyDisplay"]
    with tempfile.TemporaryDirectory() as tmp:
        binary = Path(tmp) / name
        subprocess.run(
            ["cc", "-std=c11", "-DPLAT_HOST", "-ffunction-sections", "-fdata-sections",
             "-Wl,--gc-sections", *["-I" + path for path in inc],
             source, "ios/CircuitBuddyDisplay/LogicalState.c",
             "-lm", "-o", str(binary)],
            cwd=ROOT, check=True,
        )
        subprocess.run([str(binary)], check=True)


class DisplayFeedback(unittest.TestCase):
    def test_latest_control_state_survives_constrained_sender(self):
        run_harness("tests/firmware/logical_control_pressure.c", "logical-control-pressure")

    def test_controls_jump_bulk_transfers_and_snapshot_completes(self):
        # Worst-case knob latency in steps and packets, fairness under a sweep, a tap
        # while the link is full, and final state equal to a fresh full snapshot.
        run_harness("tests/firmware/logical_priority.c", "logical-priority")

    def test_dock_diagnostics_preserves_display_queue_and_bounds_trace(self):
        run_harness("tests/firmware/dock_diag_pressure.c", "dock-diag-pressure")
