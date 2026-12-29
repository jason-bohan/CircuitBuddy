"""Collect one payload-free dock reference from a compiled FM-1 and test hub."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))

from chain import Chain, build_serve_host
from dock_reference import summarize
from hub_walkthrough import BLUNT, BP_CARD
from rhythm_card import reply
from rhythm_standin import RhythmStandin


CASES = ("ready", "refusal", "timeout", "link-loss")
FILES = [0xF0, 0, 32, 41, 1, 99, 3]


def check(condition, problem):
    if not condition:
        raise RuntimeError(problem)


def exercise(host, case):
    """Run buttons and keys through the actual hub path, with a synthetic card."""
    if case not in CASES:
        raise ValueError("Unknown dock case")
    with closing(Chain(host, {}, card=BP_CARD, hub=True)) as rig:
        rig.rhythm = RhythmStandin(image=BLUNT.read_bytes(), pack=7)
        rig.card.samples[81] = ("81_Gilt.wav", rig.card.samples[80][1])
        rig.pump(100)
        answer = rig.card.answer

        def card_response(message):
            if message == FILES + [64, 247]:
                if case == "refusal":
                    return [reply(5, [0] * 11 + [3])]
                if case == "timeout":
                    return []
            return answer(message)

        rig.card.answer = card_response
        start = len(rig.hub_log)
        for track in (3, 4, 5):  # Blunt's numbered buttons 4, 5 and 6.
            rig.rhythm_tap(track)
        rig.pump(900)
        if case == "timeout":
            check(rig.fm1_value("direct_job") != 0, "No outstanding read before timeout")
            rig.pump(4000)
        elif case == "refusal":
            check(any(way == "R->F" and msg == FILES + [5] + [0] * 11 + [3, 247]
                      for _, way, msg in rig.hub_log[start:]), "Missing refusal")
        else:
            rig.pump(2100)
            check(rig.fm1_value("bp_ready") == 2, "Buddy Play did not become ready")
            before_turn = len(rig.hub_log)
            rig.fm1_turn("PRESET", 1)
            rig.pump(1500)
            check(rig.fm1_value("bp_ready") == 2, "Preset did not become ready")
            check(any(way == "F->R" and msg[0] & 0xF0 == 0xB0 and msg[1:] == [8, 80]
                      for _, way, msg in rig.hub_log[before_turn:]), "Preset did not select Blunt")
            rig.rhythm_start()
            rig.pump(100)
            rig.fm1_key(7, 100)
            rig.pump(300)
            if case == "link-loss":
                rig.fm1_cmd("usbh unplug", lambda line: line.startswith(("ok", "fail")))
                # Only advance the FM-1 while the cable is out. Pumping both
                # ends would log traffic from a disconnected Rhythm.
                rig.fm1_run(300)
                check(rig.fm1_value("direct_connected") == 0, "Link stayed connected")
                rig.fm1_key(7, 0)
                rig.fm1_run(200)
            else:
                rig.fm1_key(7, 0)
                rig.pump(200)
                rig.rhythm_stop()
                rig.pump(120)

        sent = [msg for _, way, msg in rig.hub_log[start:] if way == "F->R"]
        check(FILES + [64, 247] in sent, "Selection did not start a card lookup")
        check(not rig.card.writes and not rig.card.written, "Unexpected card write")
        check(not any(way == "F->R" and msg[0] in (248, 250, 251, 252)
                      for _, way, msg in rig.hub_log), "Unexpected outbound transport")
        check(not rig.card.session and rig.fm1_value("direct_job") == 0, "Unfinished file session")
        ready = rig.fm1_value("bp_ready")
        check(ready == (2 if case == "ready" else 0), "Unexpected final readiness")
        report = summarize(rig.hub_log, ready=ready)
        counts = report["counts"]
        check(counts.get("F->R FILE_BEGIN") == counts.get("F->R FILE_END"), "Unbalanced file commands")
        check(not counts.get("F->R FILE_WRITE"), "Unexpected file write attempt")
        check(counts.get("F->R note_on", 0) == int(case in ("ready", "link-loss")),
              "Unexpected note count")
        report["case"] = case
        return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, default="ready")
    parser.add_argument("--out", type=Path, help="Create a new JSON file instead of using stdout")
    args = parser.parse_args(argv)
    try:
        with tempfile.TemporaryDirectory() as folder:
            result = exercise(build_serve_host(folder, hub=True), args.case)
        text = json.dumps(result, indent=2, allow_nan=False) + "\n"
        if args.out:
            with args.out.open("x", encoding="utf-8") as stream:
                stream.write(text)
        else:
            sys.stdout.write(text)
    except FileExistsError:
        parser.exit(1, "Output already exists. Choose a new file.\n")
    except (Exception, SystemExit):
        # The linked harness can include MIDI payloads in failures.
        parser.exit(1, "Dock reference failed. Check the host build and the linked tests.\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
