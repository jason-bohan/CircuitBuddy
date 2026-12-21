import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import project_store
from project_store import ProjectError, load, load_audio, save


class ProjectStoreTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.rhythm = {"pack": "Night", "slot": 4, "sample_digests": {"12": "take-a"}}
        self.song = {"name": "Pocket break", "patch": {"shape": 11}, "sequence": [36, 48],
                     "regions": {"12": [125, 880]}, "arrangement": ["A", "B", "A"]}
        save(self.folder, self.song, self.rhythm)

    def test_round_trip(self):
        self.assertEqual(load(self.folder, self.rhythm), (self.song, 1, False))

    def test_replaced_sample_or_missing_pack(self):
        for observed in (None, dict(self.rhythm, pack="Day"),
                         dict(self.rhythm, sample_digests={"12": "take-b"})):
            with self.assertRaises(ProjectError):
                load(self.folder, observed)

    def test_interrupted_save_and_retry(self):
        (self.folder / "song-1.json").write_bytes(b'{"record":')
        self.assertEqual(load(self.folder, self.rhythm), (self.song, 1, True))
        changed = dict(self.song, sequence=[40])
        self.assertEqual(save(self.folder, changed, self.rhythm), 2)
        self.assertEqual(load(self.folder, self.rhythm), (changed, 2, False))

    def test_corrupt_newest_revision(self):
        save(self.folder, dict(self.song, name="New take"), self.rhythm)
        newest = self.folder / "song-1.json"
        obj = json.loads(newest.read_bytes())
        obj["record"]["song"]["name"] = "Corrupted"
        newest.write_text(json.dumps(obj))
        self.assertEqual(load(self.folder, self.rhythm), (self.song, 1, True))

    def test_no_readable_copy(self):
        path = self.folder / "song-0.json"
        path.write_bytes(b"broken")
        with self.assertRaises(ProjectError):
            save(self.folder, self.song, self.rhythm)
        self.assertEqual(path.read_bytes(), b"broken")


class RecordedAudioTest(unittest.TestCase):
    """Milestone 5: audio is on the card and verified before a project names it."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.rhythm = {"pack": "Night", "slot": 4}
        self.song = {"name": "Buddy Backbeat"}
        self.take_a, self.take_b = b"RIFF-take-a", b"RIFF-take-b"

    def wavs(self):
        return sorted(p.name for p in (self.folder / "audio").glob("*.wav"))

    def test_take_round_trip(self):
        save(self.folder, self.song, self.rhythm, takes={"pad3": self.take_a})
        self.assertEqual(load(self.folder, self.rhythm), (self.song, 1, False))
        self.assertEqual(load_audio(self.folder, "pad3"), self.take_a)

    def test_crash_after_audio_before_project_keeps_previous(self):
        save(self.folder, self.song, self.rhythm, takes={"pad3": self.take_a})
        real = project_store.write_verified

        def fail_on_project(path, data):
            if path.suffix == ".json":
                raise OSError("card pulled")
            real(path, data)

        with mock.patch.object(project_store, "write_verified", fail_on_project):
            with self.assertRaises(OSError):
                save(self.folder, dict(self.song, name="New"), self.rhythm, takes={"pad3": self.take_b})
        self.assertEqual(load(self.folder, self.rhythm), (self.song, 1, False))
        self.assertEqual(load_audio(self.folder, "pad3"), self.take_a)
        # The orphaned take is harmless and goes at the next successful save.
        self.assertEqual(len(self.wavs()), 2)
        save(self.folder, self.song, self.rhythm, keep_audio=["pad3"])
        self.assertEqual(self.wavs(), [project_store.digest(self.take_a) + ".wav"])

    def test_audio_verification_failure_publishes_nothing(self):
        real = project_store.write_verified

        def bad_audio(path, data):
            if path.suffix == ".wav":
                raise OSError("Verification failed")
            real(path, data)

        with mock.patch.object(project_store, "write_verified", bad_audio):
            with self.assertRaises(OSError):
                save(self.folder, self.song, self.rhythm, takes={"pad3": self.take_a})
        with self.assertRaises(ProjectError):
            load(self.folder, self.rhythm)

    def test_directory_barriers_precede_publish_and_collection(self):
        events = []
        publish = project_store.publish
        def rename(src, dest):
            events.append(dest.suffix)
            publish(src, dest)
        def barrier(path):
            events.append("sync audio" if path.name == "audio" else "sync project")
        with mock.patch.object(project_store, "publish", rename), mock.patch.object(project_store, "sync_directory", barrier), \
                mock.patch.object(project_store, "collect_audio", lambda _: events.append("collect")):
            save(self.folder, self.song, self.rhythm, takes={"a": self.take_a})
        self.assertEqual(events, [".wav", "sync audio", "sync project", ".json", "sync project", "collect"])
        with mock.patch.object(project_store, "sync_directory", side_effect=OSError("reset")), self.assertRaises(OSError):
            save(self.folder, self.song, self.rhythm, takes={"b": self.take_b})
        self.assertEqual(load_audio(self.folder, "a"), self.take_a)
        self.assertFalse((self.folder / "song-1.json").exists())

    def test_invalid_audio_reference_uses_intact_revision(self):
        save(self.folder, self.song, self.rhythm, takes={"a": self.take_a})
        save(self.folder, self.song, self.rhythm, keep_audio=["a"])
        path = self.folder / "song-1.json"
        record = json.loads(path.read_bytes())["record"]
        for bad in ("../other", ["bad"], "ab"):
            record["audio"]["a"] = bad
            path.write_bytes(project_store.encode(dict(record=record, sha256=project_store.digest(project_store.encode(record)))))
            self.assertEqual(load(self.folder, self.rhythm), (self.song, 1, True))
            self.assertEqual(load_audio(self.folder, "a"), self.take_a)

    def test_previous_revision_keeps_its_audio(self):
        save(self.folder, self.song, self.rhythm, takes={"pad3": self.take_a})
        save(self.folder, self.song, self.rhythm, takes={"pad3": self.take_b})
        self.assertEqual(len(self.wavs()), 2)  # revision 1 is the fallback and still needs take a
        # Corrupt the newest revision: the fallback loads with its own audio.
        newest = self.folder / "song-1.json"
        newest.write_bytes(b"{")
        self.assertEqual(load(self.folder, self.rhythm), (self.song, 1, True))
        self.assertEqual(load_audio(self.folder, "pad3"), self.take_a)

    def test_third_save_drops_audio_no_revision_needs(self):
        for take in (b"one", b"two", b"three"):
            save(self.folder, self.song, self.rhythm, takes={"pad3": take})
        self.assertEqual(self.wavs(), sorted(project_store.digest(t) + ".wav" for t in (b"two", b"three")))

    def test_missing_or_changed_audio_is_named(self):
        save(self.folder, self.song, self.rhythm, takes={"pad3": self.take_a, "pad5": self.take_b})
        (self.folder / "audio" / (project_store.digest(self.take_b) + ".wav")).write_bytes(b"other")
        with self.assertRaisesRegex(ProjectError, "pad5"):
            load(self.folder, self.rhythm)

    def test_lost_newest_take_recovers_matching_revision_and_can_resave(self):
        save(self.folder, self.song, self.rhythm, takes={"pad3": self.take_a})
        save(self.folder, dict(self.song, name="New"), self.rhythm, takes={"pad3": self.take_b})
        previous = (self.folder / "song-0.json").read_bytes()
        missing = self.folder / "audio" / (project_store.digest(self.take_b) + ".wav")
        missing.unlink()
        self.assertEqual(load(self.folder, self.rhythm), (self.song, 1, True))
        self.assertEqual(load_audio(self.folder, "pad3"), self.take_a)

        edited = dict(self.song, name="Recovered edit")
        # A failed retry must not replace the only complete manifest.
        with mock.patch.object(project_store, "publish", side_effect=OSError("card pulled")):
            with self.assertRaisesRegex(OSError, "card pulled"):
                save(self.folder, edited, self.rhythm, keep_audio=["pad3"])
        self.assertEqual(load(self.folder, self.rhythm), (self.song, 1, True))
        self.assertEqual(save(self.folder, edited, self.rhythm, keep_audio=["pad3"]), 3)
        self.assertEqual((self.folder / "song-0.json").read_bytes(), previous)
        self.assertEqual(load(self.folder, self.rhythm), (edited, 3, False))
        self.assertEqual(load_audio(self.folder, "pad3"), self.take_a)

    def test_missing_audio_does_not_recover_from_a_different_rhythm_project(self):
        save(self.folder, self.song, self.rhythm, takes={"pad3": self.take_a})
        other = dict(self.rhythm, slot=5)
        save(self.folder, self.song, other, takes={"pad3": self.take_b})
        (self.folder / "audio" / (project_store.digest(self.take_b) + ".wav")).write_bytes(b"other")
        with self.assertRaisesRegex(ProjectError, "pad3"):
            load(self.folder, other)
        with self.assertRaisesRegex(ProjectError, "matching Rhythm"):
            load(self.folder, self.rhythm)
        with self.assertRaisesRegex(ProjectError, "pad3"):
            load_audio(self.folder, "pad3")

    def test_keep_audio_must_exist(self):
        save(self.folder, self.song, self.rhythm, takes={"pad3": self.take_a})
        with self.assertRaisesRegex(ProjectError, "pad9"):
            save(self.folder, self.song, self.rhythm, keep_audio=["pad9"])

    def test_format_1_song_opens_and_upgrades(self):
        record = dict(format=1, revision=3, rhythm=self.rhythm, song=self.song)
        envelope = dict(record=record, sha256=project_store.digest(project_store.encode(record)))
        (self.folder / "song-0.json").write_bytes(project_store.encode(envelope))
        self.assertEqual(load(self.folder, self.rhythm), (self.song, 3, False))
        self.assertEqual(save(self.folder, self.song, self.rhythm, takes={"pad3": self.take_a}), 4)
        # The format-1 file stays as the fallback until the next save replaces it.
        self.assertTrue((self.folder / "song-0.json").exists())
        newest = json.loads((self.folder / "song-1.json").read_bytes())["record"]
        self.assertEqual(newest["format"], project_store.FORMAT)

    def test_future_format_is_refused_not_overwritten(self):
        record = dict(format=99, revision=1, rhythm=self.rhythm, song=self.song, audio={})
        envelope = dict(record=record, sha256=project_store.digest(project_store.encode(record)))
        path = self.folder / "song-0.json"
        path.write_bytes(project_store.encode(envelope))
        with self.assertRaisesRegex(ProjectError, "version"):
            save(self.folder, self.song, self.rhythm)
        self.assertEqual(json.loads(path.read_bytes())["record"]["format"], 99)


def wav(frames):
    """Minimal mono 16-bit RIFF/WAVE with silent PCM."""
    data = b"\0\0" * frames
    fmt = (1).to_bytes(2, "little") + (1).to_bytes(2, "little") + (22050).to_bytes(4, "little") \
        + (44100).to_bytes(4, "little") + (2).to_bytes(2, "little") + (16).to_bytes(2, "little")
    body = b"WAVE" + b"fmt " + len(fmt).to_bytes(4, "little") + fmt + b"data" + len(data).to_bytes(4, "little") + data
    return b"RIFF" + len(body).to_bytes(4, "little") + body


def phrase(bars=1, **notes):
    return {"version": 1, "bars": bars, "automation": {"0": {"22": 48}},
            "notes": {s[1:]: {"pitch": p, "velocity": 100, "gate": 12} for s, p in notes.items()}}


class EngineTracksTest(unittest.TestCase):
    """Product 2's eight-track contract inside the one-card project (docs/ENGINE_TRACKS.md)."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.rhythm = {"pack": "Night", "slot": 4}
        S = project_store
        self.engines = [
            {"type": S.DRUM, "phrase": phrase(2, s0=36, s16=36)},
            {"type": S.WTS, "patch": [48, 3, 70]},
            {"type": S.RESAMPLE, "take": "kick", "phrase": phrase(1, s0=60)},
            {"type": S.RESAMPLE, "take": "snare", "phrase": phrase(1, s4=60)},
            {"type": S.BASS, "patch": [62, 38, 1, 1], "phrase": phrase(8, s0=40, s64=43)},
            {"type": S.WTS, "patch": [20, 0, 90], "phrase": phrase(4, s8=67)},
            {"type": S.DRUM, "samples": [0, 1, 2, 3, 4, 5, 6, 7], "phrase": phrase(1)},
            None,
        ]

    def song(self, engines=None):
        return {"name": "Buddy Backbeat", "engines": self.engines if engines is None else engines}

    def test_buddy_backbeat_survives_process_exit_before_manifest_rename(self):
        rhythm = {"pack": "00_Buddy", "slot": 1}
        kit = {"shape": 0, "positions": [20, 21, 22, 23, 28, 29, 30, 31],
               "pads": list(range(8)), "sounds": [12, 1] + [None] * 14}
        beat = phrase(1, s0=48, s8=48, s10=48, s4=49, s12=49)
        part = phrase(1, s0=53)
        part["chords"] = {"0": [{"pitch": 57, "velocity": 82, "gate": 12},
                                {"pitch": 60, "velocity": 70, "gate": 24}]}
        part["automation"] = {"0": {"22": 8}, "48": {"22": 110}}
        engines = [{"type": project_store.DRUM, "phrase": beat, "kit": kit},
                   self.engines[1], None, None, {"type": project_store.ORGAN, "patch": [3, 90],
                   "phrase": part}, None, None, None]
        good = self.song(engines)
        def sample(value):
            return wav(4)[:-8] + value.to_bytes(2, "little", signed=True) * 4
        audio = {"kick": sample(-1200), "snare": sample(511)}
        save(self.folder, good, rhythm, takes=audio)

        changed = json.loads(json.dumps(good))
        changed["engines"][0]["kit"]["sounds"][:2] = [14, 15]
        changed["engines"][4].update(patch=[1, 17], phrase=phrase(1, s4=72))
        replacement = {"kick": sample(3000), "snare": sample(-81)}
        # Kill only this disposable writer, after both new WAVs and the new
        # manifest temp file were verified. Python cleanup does not run.
        writer = """
import json, os, sys
import project_store as store
folder, song, rhythm, audio = json.load(sys.stdin)
publish = store.publish
def interrupt(source, target):
    if target.suffix == ".json":
        os._exit(73)
    publish(source, target)
store.publish = interrupt
store.save(folder, song, rhythm, takes={k: bytes.fromhex(v) for k,v in audio.items()})
"""
        result = subprocess.run([sys.executable, "-c", writer], cwd=Path(project_store.__file__).parent,
                                input=json.dumps([str(self.folder.resolve()), changed, rhythm,
                                                  {k: v.hex() for k, v in replacement.items()}]),
                                text=True, capture_output=True)
        self.assertEqual(result.returncode, 73, result.stderr)
        self.assertEqual(load(self.folder, rhythm), (good, 1, False))
        for name, data in audio.items():
            staged = self.folder / "audio" / (project_store.digest(replacement[name]) + ".wav")
            self.assertEqual(staged.read_bytes(), replacement[name])
            self.assertEqual(load_audio(self.folder, name), data)

    def test_full_rack_round_trip_with_two_takes(self):
        save(self.folder, self.song(), self.rhythm, takes={"kick": wav(4000), "snare": wav(6000)})
        song, revision, damaged = load(self.folder, self.rhythm)
        self.assertEqual(song["engines"], self.engines)
        self.assertNotEqual(load_audio(self.folder, "kick"), load_audio(self.folder, "snare"))

    def test_sixteen_sound_kit_with_moved_finger_map(self):
        kit = {"sounds": list(reversed(range(16))), "pads": [15, 0, 9, 2, 2, 11, 3, 1],
               "shape": 1, "positions": [12, 13, 14, 20, 21, 22, 28, 29]}
        p = phrase(1, s0=48)
        p["chords"] = {"0": [dict(p["notes"]["0"], pitch=pitch) for pitch in range(49, 64)]}
        self.engines[0] = {"type": project_store.DRUM, "kit": kit, "phrase": p}
        save(self.folder, self.song(), self.rhythm, takes={"kick": wav(100), "snare": wav(200)})
        self.assertEqual(load(self.folder, self.rhythm)[0]["engines"], self.engines)
        kit["pads"][7] = 16
        with self.assertRaisesRegex(ProjectError, "kit"):
            save(self.folder, self.song(), self.rhythm, keep_audio=["kick", "snare"])
        self.assertEqual(load(self.folder, self.rhythm)[0]["engines"][0]["kit"]["pads"][7], 1)

    def test_rack_resaved_without_rerecording(self):
        save(self.folder, self.song(), self.rhythm, takes={"kick": wav(4000), "snare": wav(6000)})
        edited = [dict(e) if e else e for e in self.engines]
        edited[4]["patch"] = [90, 10, 0, 0]
        save(self.folder, self.song(edited), self.rhythm, keep_audio=["kick", "snare"])
        self.assertEqual(load(self.folder, self.rhythm)[0]["engines"][4]["patch"], [90, 10, 0, 0])

    def test_bass_303_patch_round_trip_and_bad_fields(self):
        # The 303-class Bass saves ten fields; an old four-field patch still loads (docs/BASS_ENGINE.md).
        save(self.folder, self.song(), self.rhythm, takes={"kick": wav(100), "snare": wav(100)})
        engines = [dict(e) if e else e for e in self.engines]
        engines[4]["patch"] = [40, 108, 0, 2, 112, 40, 118, 40, 0, 64]
        save(self.folder, self.song(engines), self.rhythm, keep_audio=["kick", "snare"])
        self.assertEqual(load(self.folder, self.rhythm)[0]["engines"][4]["patch"], [40, 108, 0, 2, 112, 40, 118, 40, 0, 64])
        for bad in ([40, 108, 0, 2, 112, 40, 118, 40, 0, 128], [40, 108, 2, 2, 1, 1, 1, 1, 1, 1],
                    [40, 108, 0, 2, 112], [40, 108, 0, 2, 1, 1, 1, 1, 1, 1, 1]):
            engines[4]["patch"] = bad
            with self.assertRaisesRegex(ProjectError, "Track 5"):
                save(self.folder, self.song(engines), self.rhythm, keep_audio=["kick", "snare"])

    def test_synth_arp_modes_survive_reopen(self):
        S = project_store
        engines = [None, {"type": S.WTS, "patch": [48, 0, 64], "arp": 2}]
        for kind, mode in ((S.WTS, 0), (S.CHORD, 1), (S.FM, 2), (S.ORGAN, 3), (S.FORMANT, 1)):
            engines.append({"type": kind, "arp": mode, "phrase": phrase(1)})
        save(self.folder, self.song(engines), self.rhythm)
        self.assertEqual(load(self.folder, self.rhythm)[0]["engines"], engines)
        for kind, mode in ((S.DRUM, 1), (S.BASS, 1), (S.WTS, True), (S.WTS, 4)):
            with self.subTest(kind=kind, mode=mode), self.assertRaisesRegex(ProjectError, "arpeggiator"):
                save(self.folder, self.song(engines + [{"type": kind, "arp": mode, "phrase": phrase(1)}]), self.rhythm)

    def test_chord_track_round_trip_and_bad_patch(self):
        S = project_store
        engines = [dict(e) if e else e for e in self.engines]
        engines[7] = {"type": S.CHORD, "patch": [3, 2, 1, 90], "phrase": phrase(2, s0=60)}
        save(self.folder, self.song(engines), self.rhythm, takes={"kick": wav(100), "snare": wav(100)})
        self.assertEqual(load(self.folder, self.rhythm)[0]["engines"][7]["patch"], [3, 2, 1, 90])
        engines[7] = {"type": S.CHORD, "patch": [3, 4, 1, 90], "phrase": phrase(2, s0=60)}   # voicing 4 does not exist
        with self.assertRaisesRegex(ProjectError, "Track 8"):
            save(self.folder, self.song(engines), self.rhythm, keep_audio=["kick", "snare"])

    def test_scoped_controls_round_trip_and_reject_the_wrong_engine(self):
        lanes = [None] * 8
        for slot, (kind, points) in enumerate([
                (project_store.BASS, {"16": 8, "17": 92}), (project_store.CHORD, {"18": 65}),
                (project_store.FM, {"19": 7, "20": 84, "23": 51}), (project_store.ORGAN, {"22": 99}),
                (project_store.FORMANT, {"21": 44, "24": 87})], start=2):
            lanes[slot] = {"type": kind, "phrase": dict(phrase(1), automation={"6": points})}
        lanes[4]["phrase"]["automationByEngine"] = {"4": {"60": {"16": 12}}}
        song = self.song(lanes)
        save(self.folder, song, self.rhythm)
        self.assertEqual(load(self.folder, self.rhythm), (song, 1, False))
        for wrong in [{"60": {"19": 12}}, {"96": {"16": 12}}, {"60": {"16": 128}}]:
            with self.subTest(parked=wrong):
                broken = json.loads(json.dumps(song))
                broken["engines"][4]["phrase"]["automationByEngine"]["4"] = wrong
                with self.assertRaisesRegex(ProjectError, "automation"):
                    save(self.folder, broken, self.rhythm)
        lanes[2]["phrase"]["automation"] = {"6": {"23": 50}}
        with self.assertRaisesRegex(ProjectError, "automation"):
            save(self.folder, self.song(lanes), self.rhythm)

    def test_take_must_be_in_project(self):
        with self.assertRaisesRegex(ProjectError, "Track 4: take snare"):
            save(self.folder, self.song(), self.rhythm, takes={"kick": wav(4000)})
        self.assertFalse((self.folder / "audio").exists())  # refused before anything was written

    def test_take_longer_than_one_take_is_refused(self):
        with self.assertRaisesRegex(ProjectError, "Track 3: take is longer"):
            save(self.folder, self.song(), self.rhythm, takes={"kick": wav(32769), "snare": wav(100)})

    def test_load_revalidates_older_checksummed_engine_archive(self):
        save(self.folder, self.song(), self.rhythm, takes={"kick": wav(100), "snare": wav(200)})
        path = self.folder / "song-0.json"
        record = json.loads(path.read_bytes())["record"]
        record["song"]["engines"][4]["phrase"]["notes"]["0"]["scan"] = 199
        path.write_bytes(project_store.encode(dict(record=record, sha256=project_store.digest(project_store.encode(record)))))
        with self.assertRaisesRegex(ProjectError, "Scan"):
            load(self.folder, self.rhythm)

    def test_malformed_engine_takes_and_locks_are_refused_before_publish(self):
        for bad in (b"not a wave", wav(100)[:-2], wav(100).replace(b"data", b"junk"),
                    wav(100).replace(b"fmt ", b"junk")):
            with self.assertRaisesRegex(ProjectError, "PCM"):
                save(self.folder, self.song(), self.rhythm, takes={"kick": bad, "snare": wav(1)})
        for field, value in (("chords", [1]), ("version", True), ("bars", 2**53)):
            original = self.engines[4]["phrase"].copy()
            self.engines[4]["phrase"][field] = value
            with self.assertRaises(ProjectError):
                save(self.folder, self.song(), self.rhythm, takes={"kick": wav(1), "snare": wav(1)})
            self.engines[4]["phrase"] = original
        self.engines[4]["phrase"]["notes"]["0"]["scan"] = 128
        with self.assertRaisesRegex(ProjectError, "Scan"):
            save(self.folder, self.song(), self.rhythm, takes={"kick": wav(1), "snare": wav(1)})
        self.assertFalse((self.folder / "audio").exists())

    def kit_track(self):
        """A 16-sound kit with base Start/cutoff and two locked hits (docs/PARAMETER_LOCKS.md)."""
        kit = {"sounds": list(range(16)), "pads": list(range(8)), "shape": 4,
               "positions": [0, 1, 2, 3, 8, 9, 10, 11],
               "start": [0] * 15 + [40], "cutoff": [127] * 15 + [90]}
        beat = phrase(1, s0=48, s4=63, s8=48)
        kit["drive"] = [0] * 15 + [28]
        beat["notes"]["0"].update(start=20, cutoff=64, drive=100)
        beat["notes"]["4"].update(start=127)
        beat["chords"] = {"0": [{"pitch": 49, "velocity": 90, "gate": 6, "cutoff": 0}]}
        return {"type": project_store.DRUM, "kit": kit, "phrase": beat}

    def test_kit_start_and_cutoff_locks_survive_save_and_reopen(self):
        self.engines[0] = self.kit_track()
        save(self.folder, self.song(), self.rhythm, takes={"kick": wav(100), "snare": wav(200)})
        self.assertEqual(load(self.folder, self.rhythm)[0]["engines"], self.engines)
        # Clear only the cutoff lock: Start stays on that hit, the other hit is untouched.
        edited = json.loads(json.dumps(self.engines))
        del edited[0]["phrase"]["notes"]["0"]["cutoff"]
        save(self.folder, self.song(edited), self.rhythm, keep_audio=["kick", "snare"])
        notes = load(self.folder, self.rhythm)[0]["engines"][0]["phrase"]["notes"]
        self.assertEqual((notes["0"].get("start"), "cutoff" in notes["0"], notes["4"]["start"]), (20, False, 127))
        # Scan-only and lock-free material, saved before kit locks existed, still loads unchanged.
        legacy = [{"type": project_store.DRUM, "phrase": phrase(2, s0=36, s16=36)}, self.engines[1],
                  None, None, {"type": project_store.WTS, "patch": [20, 0, 90], "phrase": phrase(1, s0=60)}]
        legacy[4]["phrase"]["notes"]["0"]["scan"] = 99
        before = json.loads(json.dumps(legacy))
        save(self.folder, {"name": "Legacy", "engines": legacy}, self.rhythm)
        self.assertEqual(load(self.folder, self.rhythm)[0]["engines"], before)

    def test_a_synth_lane_fill_survives_save_and_a_bad_one_is_refused(self):
        # Track 5 Bass keeps its Fill section (Patterns + pad 2) beside its Verse phrase.
        self.engines[4] = {**self.engines[4], "fill": phrase(1, s0=45)}
        save(self.folder, self.song(), self.rhythm, takes={"kick": wav(1), "snare": wav(1)})
        self.assertEqual(load(self.folder, self.rhythm)[0]["engines"][4]["fill"], phrase(1, s0=45))
        for track, fill, message in ((4, {"bars": 1}, "phrase"), (0, phrase(1, s0=36), "Fill owner")):
            engines = [e and dict(e) for e in self.engines]
            engines[track] = {**engines[track], "fill": fill}
            with self.subTest(message=message), self.assertRaisesRegex(ProjectError, message):
                save(self.folder, self.song(engines), self.rhythm, takes={"kick": wav(1), "snare": wav(1)})

    def test_bad_kit_locks_are_refused_before_publish(self):
        def bad(change):
            track = self.kit_track()
            change(track)
            self.engines[0] = track
            return self.song()
        cases = [
            (lambda t: t["phrase"]["notes"]["0"].update(start=128), "start lock"),
            (lambda t: t["phrase"]["chords"]["0"][0].update(drive=128), "drive lock"),
            (lambda t: t["phrase"]["notes"]["4"].update(cutoff=-1), "cutoff lock"),
            (lambda t: t["phrase"]["notes"]["4"].update(cutoff=True), "cutoff lock"),
            (lambda t: t["phrase"]["notes"]["4"].update(start=None), "start lock"),
            (lambda t: t["phrase"]["chords"]["0"][0].update(cutoff=200), "cutoff lock"),
            (lambda t: t["kit"].update(start=[0] * 15), "drum kit"),
            (lambda t: t["kit"]["cutoff"].__setitem__(3, 128), "drum kit"),
            (lambda t: t["kit"].update(cutoff=None), "drum kit"),
        ]
        for change, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(ProjectError, message):
                save(self.folder, bad(change), self.rhythm, takes={"kick": wav(1), "snare": wav(1)})
        self.assertFalse((self.folder / "audio").exists())

    def test_load_revalidates_older_archive_with_bad_kit_lock(self):
        self.engines[0] = self.kit_track()
        save(self.folder, self.song(), self.rhythm, takes={"kick": wav(100), "snare": wav(200)})
        path = self.folder / "song-0.json"
        record = json.loads(path.read_bytes())["record"]
        record["song"]["engines"][0]["phrase"]["notes"]["0"]["start"] = 300
        path.write_bytes(project_store.encode(dict(record=record, sha256=project_store.digest(project_store.encode(record)))))
        with self.assertRaisesRegex(ProjectError, "start lock"):
            load(self.folder, self.rhythm)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_kit_lock_rules_match_the_bridge(self):
        """The same tracks through web/ checkKit + checkedPhrase and through check_engines."""
        tracks = []
        for change in (lambda t: None,
                       lambda t: t["phrase"]["notes"]["0"].update(start=128),
                       lambda t: t["phrase"]["notes"]["0"].update(cutoff=0),
                       lambda t: t["phrase"]["notes"]["4"].update(start=-1),
                       lambda t: t["phrase"]["notes"]["4"].update(cutoff=None),
                       lambda t: t["phrase"]["chords"]["0"][0].update(start=127),
                       lambda t: t["phrase"]["chords"]["0"][0].update(start=128),
                       lambda t: t["kit"].pop("start"),
                       lambda t: t["kit"].update(start=[0] * 17),
                       lambda t: t["kit"]["cutoff"].__setitem__(0, 128),
                       lambda t: t["kit"]["start"].__setitem__(0, 127)):
            track = self.kit_track()
            change(track)
            tracks.append(track)
        script = """
import {checkedPhrase} from "./web/engine-slots.js";
import {checkKit} from "./web/drum-kit.js";
let input=""; process.stdin.on("data",d=>input+=d).on("end",()=>{
  console.log(JSON.stringify(JSON.parse(input).map(t=>{
    try{checkKit(t.kit);checkedPhrase(t.phrase,16);return true}catch{return false}})));
});
"""
        root = Path(__file__).resolve().parents[2]
        result = subprocess.run(["node", "--input-type=module", "-e", script], cwd=root,
                                input=json.dumps(tracks), text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        bridge = json.loads(result.stdout)

        def desktop(track):
            try:
                project_store.check_engines([track], {})
                return True
            except ProjectError:
                return False
        self.assertEqual([desktop(t) for t in tracks], bridge)
        self.assertEqual(bridge, [True, False, True, False, False, True, False, True, False, False, True])

    def test_takes_over_the_ram_pool_are_refused(self):
        with self.assertRaisesRegex(ProjectError, "RAM pool"):
            save(self.folder, self.song(), self.rhythm, takes={"kick": wav(30000), "snare": wav(30000)})  # 2 x 1.36 s > 2.23 s pool

    def test_bad_tracks_are_refused(self):
        S = project_store
        cases = [
            ("Track 1", lambda e: e.__setitem__(0, {"type": S.BASS, "phrase": phrase()})),
            ("Track 2", lambda e: e.__setitem__(1, {"type": S.WTS, "patch": [48, 4, 70]})),
            ("Track 5", lambda e: e.__setitem__(4, {"type": S.BASS, "patch": [62, 38, 2, 1], "phrase": phrase()})),
            ("Track 6", lambda e: e.__setitem__(5, {"type": S.WTS, "take": "kick", "phrase": phrase()})),
            ("Track 7", lambda e: e.__setitem__(6, {"type": S.DRUM, "samples": [0] * 7, "phrase": phrase()})),
            ("note", lambda e: e.__setitem__(5, {"type": S.WTS, "phrase": phrase(1, s16=60)})),
        ]
        for name, change in cases:
            engines = [dict(e) if e else e for e in self.engines]
            change(engines)
            with self.subTest(name), self.assertRaisesRegex(ProjectError, name if name.startswith("Track") else "phrase note"):
                save(self.folder, self.song(engines), self.rhythm, takes={"kick": wav(100), "snare": wav(100)})

    def test_kit_on_track_three_and_dual_kit_reopen(self):
        track3_kit = self.kit_track()
        track3_kit["kit"]["pads"][0] = 12
        wts_track2 = {"type": project_store.WTS, "patch": [0, 2, 42]}
        engines = [None, wts_track2, track3_kit, None, None, None, None, None]
        save(self.folder, self.song(engines), self.rhythm, takes={"kick": wav(100), "snare": wav(200)})
        reopened = load(self.folder, self.rhythm)[0]["engines"]
        self.assertIsNone(reopened[0])
        self.assertEqual(reopened[1], wts_track2)
        self.assertEqual(reopened[2], track3_kit)

        # Dual-kit: Track 1 and Track 3 both hold independent Drum Kits while WTS stays on Track 2.
        track1_kit = self.kit_track()
        track1_kit["kit"]["sounds"] = list(reversed(range(16)))
        track1_kit["kit"]["pads"][0] = 7
        dual = [track1_kit, wts_track2, track3_kit, None, None, None, None, None]
        save(self.folder, self.song(dual), self.rhythm, keep_audio=["kick", "snare"])
        reopened_dual = load(self.folder, self.rhythm)[0]["engines"]
        self.assertEqual(reopened_dual[0], track1_kit)
        self.assertEqual(reopened_dual[1], wts_track2)
        self.assertEqual(reopened_dual[2], track3_kit)

        # Track 2 still refuses a Drum Kit.
        bad_track2 = [None, track3_kit, None, None, None, None, None, None]
        with self.assertRaisesRegex(ProjectError, "Invalid drum kit"):
            project_store.check_engines(bad_track2, {})


if __name__ == "__main__":
    unittest.main()
