"""Track 2 shares the revision-checked simulator card with the other Buddy parts."""
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_rings_project import rings
from test_song_simulator import backbeat, call, running


class TrackTwoCard(unittest.TestCase):
    def test_partial_and_legacy_saves_keep_assignment_until_explicit_wts_restore(self):
        song = backbeat()
        bass = dict(engine="Bass", cutoff=127)
        wts = dict(engine="WTS", cutoff=0)
        lane = dict(length=16, notes=[], level=78, base=60)
        with tempfile.TemporaryDirectory() as card:
            with running(card) as url:
                call(url, song)
                self.assertEqual(call(url), dict(pattern=song, revision=1, recovered=False))
                call(url, dict(revision=1, pattern=dict(song, trackTwo=bass)))
            with running(card) as url:
                self.assertEqual(call(url), dict(pattern=dict(song, trackTwo=bass), revision=2, recovered=False))
                call(url, dict(revision=2, pattern=dict(song, bpm=111)))
                song["bpm"] = 111
                self.assertEqual(call(url)["pattern"], dict(song, trackTwo=bass))
                call(url, dict(song, trackTwo=wts))
                call(url, song)
                rings(url, dict(revision=5, rings=lane, hits=[[0, 1, True]]))
                song["steps"][1]["on"] = True
                self.assertEqual(call(url), dict(pattern=dict(song, trackTwo=bass, rings=lane),
                                                 revision=6, recovered=False))
                with self.assertRaises(HTTPError) as stale:
                    call(url, dict(revision=5, pattern=dict(song, trackTwo=wts)))
                self.assertEqual(stale.exception.code, 409)
                call(url, dict(revision=6, pattern=dict(song, trackTwo=wts)))
            with running(card) as url:
                self.assertEqual(call(url), dict(pattern=dict(song, trackTwo=wts, rings=lane),
                                                 revision=7, recovered=False))

    def test_invalid_track_two_never_replaces_the_saved_revision(self):
        song = dict(backbeat(), trackTwo=dict(engine="Bass", cutoff=73, resonance=110))
        invalid = [None, "Bass", [], {}, {"engine": "Bass"}, {"cutoff": 73},
                   dict(engine="Organ", cutoff=73), dict(engine="Bass", cutoff=73, level=64),
                   dict(engine="Bass", cutoff=73, resonance=10, extra=1)]
        invalid.extend(dict(engine="Bass", cutoff=value) for value in (-1, 128, True, 0.5, "73"))
        invalid.extend(dict(engine="Bass", cutoff=73, resonance=value) for value in (-1, 128, True, 0.5, "110", None))
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            call(url, dict(revision=0, pattern=song))
            for track in invalid:
                with self.subTest(track=track), self.assertRaises(HTTPError) as bad:
                    call(url, dict(revision=1, pattern=dict(song, trackTwo=track)))
                self.assertEqual(bad.exception.code, 400)
            self.assertEqual(call(url), dict(pattern=song, revision=1, recovered=False))

    def test_legacy_cutoff_only_track_two_remains_valid_and_recalls(self):
        song = dict(backbeat(), trackTwo=dict(engine="Bass", cutoff=73))
        with tempfile.TemporaryDirectory() as card:
            with running(card) as url:
                call(url, dict(revision=0, pattern=song))
            with running(card) as url:
                self.assertEqual(call(url), dict(pattern=song, revision=1, recovered=False))

    def test_bass_loop_persists_and_survives_partial_save_while_invalid_is_rejected(self):
        song = dict(backbeat(), trackTwo=dict(engine="Bass", cutoff=88))
        bass_loop = dict(length=16, notes=[dict(step=0, pitch=48, velocity=110, gate=3),
                                           dict(step=8, pitch=55, velocity=96, gate=2)], rotor={})
        invalid_loops = [None, [], {}, dict(length=12, notes=[], rotor={}),
                         dict(length=16, notes=[dict(step=0, pitch=48, velocity=0, gate=2)], rotor={}),
                         dict(length=16, notes=[dict(step=0, pitch=48, velocity=100, gate=2)], rotor={"0": 64})]
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            call(url, dict(revision=0, pattern=dict(song, bassLoop=bass_loop)))
            self.assertEqual(call(url), dict(pattern=dict(song, bassLoop=bass_loop), revision=1, recovered=False))
            # A partial save without bassLoop preserves the saved Bass phrase.
            call(url, dict(revision=1, pattern=dict(song, bpm=118)))
            self.assertEqual(call(url), dict(pattern=dict(song, bpm=118, bassLoop=bass_loop),
                                             revision=2, recovered=False))
            for bad_loop in invalid_loops:
                with self.subTest(bad_loop=bad_loop), self.assertRaises(HTTPError) as bad:
                    call(url, dict(revision=2, pattern=dict(song, bpm=118, bassLoop=bad_loop)))
                self.assertEqual(bad.exception.code, 400)
            self.assertEqual(call(url)["revision"], 2)

    def test_non_default_bass_cutoff_resonance_and_phrase_recall_after_cold_reload(self):
        song = dict(backbeat(), trackTwo=dict(engine="Bass", cutoff=91, resonance=104))
        bass_loop = dict(length=16, notes=[dict(step=0, pitch=45, velocity=112, gate=3),
                                           dict(step=8, pitch=52, velocity=98, gate=2)], rotor={})
        with tempfile.TemporaryDirectory() as card:
            with running(card) as url:
                self.assertEqual(call(url, dict(revision=0, pattern=dict(song, bassLoop=bass_loop))),
                                 {"revision": 1})
            with running(card) as url:
                recalled = call(url)
                self.assertEqual(recalled, dict(pattern=dict(song, bassLoop=bass_loop),
                                                revision=1, recovered=False))
                self.assertEqual(recalled["pattern"]["trackTwo"], dict(engine="Bass", cutoff=91, resonance=104))
                self.assertEqual(recalled["pattern"]["bassLoop"], bass_loop)
                self.assertEqual([i for i in range(16) if recalled["pattern"]["steps"][i]["on"]], [0, 8, 10])
                # A partial save without trackTwo or bassLoop keeps both across another cold reload.
                call(url, dict(revision=1, pattern=dict(backbeat(), bpm=124)))
            with running(card) as url:
                reloaded = call(url)
                self.assertEqual(reloaded["revision"], 2)
                self.assertEqual(reloaded["pattern"]["bpm"], 124)
                self.assertEqual(reloaded["pattern"]["trackTwo"], dict(engine="Bass", cutoff=91, resonance=104))
                self.assertEqual(reloaded["pattern"]["bassLoop"], bass_loop)
                self.assertEqual([i for i in range(16) if reloaded["pattern"]["steps"][i]["on"]], [0, 8, 10])
