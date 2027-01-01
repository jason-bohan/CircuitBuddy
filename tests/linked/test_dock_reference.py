# SPDX-License-Identifier: MPL-2.0
"""The dock reference compares control flow, never the captured song."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from dock_reference import FILE, IN, OUT, TRUNCATE_AT, bluetooth_report, compare, main, summarize


def frame(*body):
    return FILE + bytes(body) + b"\xf7"


def session(reply):
    return [(100, OUT, frame(64)), (130, IN, reply), (150, OUT, frame(65))]


def viewer(*events):
    rows = [dict(ms=(0xfffffffe + i) & 0xffffffff, kind=k, a=a, b=b, c=c)
            for i, (k, a, b, c) in enumerate(events)]
    frames = [dict(session=12, frame=i // 4, dropped=0, events=rows[i:i+4])
              for i in range(0, len(rows), 4)]
    return dict(schema="circuitbuddy-dock-trace-v1", session=12, gaps=0, localLost=0,
                remoteLost=0, frames=frames)


class BluetoothViewer(unittest.TestCase):
    def test_compare_only_shared_operations_across_timestamp_wrap(self):
        doc = viewer((10, 64, 1, 0), (11, 4, 0, 0), (10, 11, 1, 0),
                     (11, 11, 0, 0), (10, 65, 1, 0), (5, 208, 6, 14),
                     (2, 0x90, 72, 123), (1, 252, 0, 0))
        observed = bluetooth_report(doc)
        self.assertEqual(observed["bp_ready"], 2)
        self.assertEqual(observed["events"][-1]["ms"], 7)
        self.assertEqual(observed["counts"]["F->R note_on"], 1)
        self.assertNotIn("123", json.dumps(observed))
        rows = session(frame(4))
        rows[2:2] = [(131, OUT, frame(11, 5, 7, 2)), (132, IN, frame(11, 5, 7, 1, 0)),
                     (133, IN, frame(12, 5, 7, 1, *b"private"))]
        self.assertEqual(compare(summarize(rows), observed)["operations"], 5)

    def test_exact_open_prefix_may_be_clipped_not_different(self):
        rows = session(frame(4))
        rows[2:2] = [(131, OUT, frame(11, 5, 7, 2)), (132, IN, frame(11, 5, 7, 1, 0))]
        reference = summarize(rows)
        prefix = [(10, 64, 1, 0), (11, 4, 0, 0), (10, 11, 1, 0), (11, 11, 0, 0)]
        observed = bluetooth_report(viewer(*prefix))
        self.assertEqual(compare(reference, observed), {
            "result": "inconclusive", "reason": "capture ended before file session closed",
            "first_missing_operation": 5, "expected_operations": 5, "observed_operations": 4,
        })
        full = bluetooth_report(viewer(*prefix, (10, 65, 1, 0)))
        self.assertEqual(compare(reference, full), {"result": "same file operations", "operations": 5})
        # Explicit divergence/refusal takes precedence over the missing tail.
        refused = bluetooth_report(viewer(prefix[0], (11, 5, 3, 0)))
        self.assertEqual(compare(reference, refused)["first_difference"], 2)
        failed = bluetooth_report(viewer(*prefix, (9, 7, 2, 0)))
        self.assertEqual(compare(reference, failed)["result"], "different")
        # The USB count mismatch remains useful to the deterministic test hub.
        self.assertEqual(compare(reference, summarize(rows[:-1]))["first_difference"], 5)
        # A shorter trace of a completely closed session retains length mismatch.
        extra = summarize(rows + [(180, OUT, frame(64)), (190, OUT, frame(65))])
        self.assertEqual(compare(extra, full)["result"], "different")

    def test_closed_matching_file_headers_can_hide_lookup_failure(self):
        rows = session(frame(4))
        rows[2:2] = [(131, OUT, frame(11, 5, 7, 2)), (132, IN, frame(11, 5, 7, 1, 0)),
                     (133, IN, frame(12, 5, 7, 1, *b"private"))]
        reference = summarize(rows)
        prefix = [(10, 64, 1, 0), (11, 4, 0, 0), (10, 11, 1, 0), (11, 11, 0, 0)]
        end = (10, 65, 1, 0)
        timeout = (9, 7, 1, 0)
        expected = {"result": "inconclusive",
                    "reason": "file operation order matched but FM-1 reported a job failure",
                    "operations": 5}
        failed = viewer(*prefix, timeout, end)
        observed = bluetooth_report(failed)
        self.assertEqual(observed["events"][-2]["detail"], "timeout")
        self.assertEqual(compare(reference, observed), expected)
        # Other failure reasons and even a later ready beacon cannot erase
        # the failure recorded during the compared session.
        for reason in (2, 3, 4, 5):
            doc = viewer(*prefix, (9, 7, reason, 0), end, (5, 208, 6, 14))
            self.assertEqual(compare(reference, bluetooth_report(doc)), expected)
        matched = {"result": "same file operations", "operations": 5}
        for doc in (viewer(*prefix, end), viewer(timeout, *prefix, end),
                    viewer(*prefix, end, timeout)):
            self.assertEqual(compare(reference, bluetooth_report(doc)), matched)
        # An unrelated earlier failure does not make a clipped prefix different.
        clipped = compare(reference, bluetooth_report(viewer(timeout, *prefix)))
        self.assertEqual(clipped["reason"], "capture ended before file session closed")
        # A failure in the second apparent success is still a failure.
        second = summarize(rows + [(ms + 100, direction, data) for ms, direction, data in rows])
        self.assertEqual(compare(second, bluetooth_report(viewer(*prefix, end, *prefix, timeout, end))),
                         dict(expected, operations=10))
        # The public offline CLI must not exit successfully for this trace.
        with TemporaryDirectory() as folder:
            raw, ref = Path(folder) / "capture.json", Path(folder) / "report.json"
            raw.write_text(json.dumps(failed))
            ref.write_text(json.dumps(reference))
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(main([str(raw), "--against", str(ref)]), 1)
            self.assertEqual(json.loads(output.getvalue())["comparison"], expected)

    def test_loss_and_session_change_rejected(self):
        doc = viewer(*[(10, 64, 1, 0)] * 5)
        for field in ("gaps", "localLost", "remoteLost"):
            with self.assertRaises(ValueError):
                bluetooth_report(dict(doc, **{field: 1}))
        for field, val in (("session", 13), ("frame", 3), ("dropped", 1)):
            bad = dict(doc["frames"][1], **{field: val})
            with self.assertRaises(ValueError):
                bluetooth_report(dict(doc, frames=[doc["frames"][0], bad]))

    def test_refused_and_ambiguous_transfers(self):
        refused = bluetooth_report(viewer((10, 64, 1, 0), (11, 5, 3, 0), (9, 7, 2, 0), (10, 65, 1, 0)))
        self.assertIsNone(refused["bp_ready"])
        self.assertEqual(refused["events"][1]["detail"], "refused-03")
        self.assertEqual(refused["events"][2]["detail"], "refused")
        for middle in ((10, 1, 1, 0), (10, 11, 0, 0), (7, 14, 0, 0), (10, 2, 1, 0)):
            report = bluetooth_report(viewer((10, 64, 1, 0), middle, (10, 65, 1, 0)))
            self.assertEqual(compare(report, report)["result"], "inconclusive")


class DockReference(unittest.TestCase):
    def test_no_song_or_performance_payload_and_no_inferred_ready(self):
        rows = session(frame(4, *bytes(12)))
        rows[2:2] = [(131, OUT, frame(11, 5, 7, 2)),
                     (132, IN, frame(12, 5, 7, 3, *b"PRIVATE.wav")),
                     (133, IN, frame(2, *b"PRIVATE")),
                     (134, OUT, [0x90, 67, 96]), (135, OUT, [0x90, 67, 0])]
        result = summarize(rows)
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertEqual(result["counts"]["F->R note_on"], 1)
        self.assertEqual(result["counts"]["F->R note_off"], 1)
        self.assertEqual(result["events"][-1]["ms"], 50)
        self.assertIsNone(result["bp_ready"])
        self.assertEqual(len(result["events"]), 6)

    def test_rejects_write_unknown_or_dropped_even_after_output_fills(self):
        rows = session(frame(4))
        for message in [frame(1, *bytes(11), 1, *bytes(8)), frame(2), frame(3), frame(7), frame(6)]:
            trace = summarize(rows + [(160, OUT, message)])
            self.assertEqual(compare(trace, trace)["result"], "inconclusive")
        trace = summarize([(i, OUT, frame(64)) for i in range(TRUNCATE_AT + 4)]
                          + [(999, OUT, frame(7))])
        self.assertEqual(len(trace["events"]), TRUNCATE_AT)
        self.assertEqual(trace["dropped"], 5)
        self.assertEqual(trace["counts"]["F->R FILE_WRITE"], 1)
        self.assertEqual(compare(trace, trace)["result"], "inconclusive")

    def test_reports_first_mismatch_ignoring_clock_and_time_origin(self):
        rows = session(frame(4, *bytes(12)))
        reference = summarize(rows, ready=2)
        later = [(0, IN, [248])] + [(ms + 50, way, data) for ms, way, data in rows]
        self.assertEqual(compare(reference, summarize(later))["operations"], 3)
        refused = summarize(session(frame(5, *bytes(11), 3)))
        self.assertEqual(refused["events"][1]["detail"], "refused-03")
        self.assertEqual(compare(reference, refused)["first_difference"], 2)
        self.assertEqual(compare(reference, summarize(rows[:-1]))["first_difference"], 3)
        for incomplete in ([], rows[1:], rows[:-1], rows[:1] + rows, rows + rows[-1:]):
            report = summarize(incomplete)
            self.assertEqual(compare(report, report)["result"], "inconclusive")

    def test_cli_compares_usb_without_disclosing_input_on_errors(self):
        with TemporaryDirectory() as folder:
            raw, ref = Path(folder) / "capture.json", Path(folder) / "report.json"
            raw.write_text(json.dumps({"usb": [
                [">", 2, 1, "DATA", "04f0002004290163070340f7"],
                [">", 4, 1, "DATA", "04f0002004290163070341f7"]]}))
            ref.write_text(json.dumps(summarize(session(frame(4)))))
            output, errors = io.StringIO(), io.StringIO()
            with redirect_stdout(output), redirect_stderr(errors):
                self.assertEqual(main([str(raw), "--against", str(ref)]), 1)
                self.assertEqual(json.loads(output.getvalue())["comparison"]["first_difference"], 2)
                raw.write_text('{"usb": "PRIVATE"}')
                self.assertEqual(main([str(raw)]), 2)
            self.assertNotIn("PRIVATE", output.getvalue() + errors.getvalue())
