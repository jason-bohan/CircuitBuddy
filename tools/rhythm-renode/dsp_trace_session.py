"""Renode 1.17.1 IronPython: record the Rhythm's SPI2 sound-chip traffic over a fixed scenario.

Loaded by dsp_trace.py run; not meant to be started by hand. The machine must use
RhythmDspRecorder as sysbus.spi2.spi2Idle. Every scenario step writes an M marker into
the trace first, so the decoder can say which exchange belongs to which action.
"""
import json

from renode_usb_server import LiveRhythmUsbServer

def default_scenario():
    """(marker, kind, argument) steps. Track t uses MIDI channel t (factory default)."""
    steps = [("idle", "tick", 500)]
    for t in range(8):
        steps.append(("note on track %d note 60 vel 100" % (t + 1), "midi", ["%02x%02x%02x%02x" % (0x09, 0x90 + t, 60, 100)]))
        steps.append(("hold", "tick", 200))
        steps.append(("note off track %d" % (t + 1), "midi", ["%02x%02x%02x%02x" % (0x08, 0x80 + t, 60, 0)]))
        steps.append(("gap", "tick", 200))
    for vel in (1, 64, 127):
        steps.append(("note on track 1 vel %d" % vel, "midi", ["%02x%02x%02x%02x" % (0x09, 0x90, 60, vel)]))
        steps.append(("hold", "tick", 150))
        steps.append(("note off track 1", "midi", ["%02x%02x%02x%02x" % (0x08, 0x80, 60, 0)]))
        steps.append(("gap", "tick", 150))
    for cc, name in ((29, "level"), (30, "pan"), (21, "pitch"), (27, "filter"), (28, "resonance"),
                     (25, "distortion"), (31, "reverb send"), (32, "delay send"), (8, "sample slot")):
        for value in (0, 64, 127):
            steps.append(("cc %d %s track 1 = %d" % (cc, name, value), "midi",
                          ["%02x%02x%02x%02x" % (0x0B, 0xB0, cc, value)]))
            steps.append(("settle", "tick", 150))
    steps.append(("start", "midi", ["0ffa0000"]))
    steps.append(("running", "tick", 1000))
    steps.append(("stop", "midi", ["0ffc0000"]))
    steps.append(("after stop", "tick", 300))
    return steps


def run_dsp_capture(machine, trace_path, summary_path, boot_ms=6000, scenario=None):
    recorder = machine["sysbus.spi2.spi2Idle"]
    recorder.StartTrace(trace_path)
    summary = {"boot_ms": boot_ms, "steps": [], "error": None}
    server = LiveRhythmUsbServer(machine)
    try:
        recorder.Mark("boot")
        server.tick(boot_ms)
        recorder.Mark("usb enumerate")
        summary["enum"] = server.enumerate_midi()
        server.pump(50, 5)
        for marker, kind, arg in (scenario or default_scenario()):
            recorder.Mark(marker)
            before = recorder.BytesTransferred
            if kind == "tick":
                packets = server.pump(int(arg), 5)
            else:
                packets = server.send_midi_packets(arg, 20, 5)
            summary["steps"].append({"marker": marker, "spi2_bytes": int(recorder.BytesTransferred - before),
                                     "usb_in": packets})
    except Exception as exc:
        summary["error"] = str(exc)
    finally:
        recorder.Mark("end")
        summary.update({"ms": server.ms, "spi2_bytes": int(recorder.BytesTransferred),
                        "spi2_recorded": int(recorder.Recorded), "status_query_matches": int(recorder.StatusQueryMatches),
                        "transmissions": int(recorder.Transmissions)})
        recorder.StopTrace()
        with open(summary_path, "w") as handle:
            handle.write(json.dumps(summary, indent=1, sort_keys=True))
        print("DSP_TRACE_DONE " + json.dumps({k: summary[k] for k in ("ms", "spi2_bytes", "error")}))
    return summary
