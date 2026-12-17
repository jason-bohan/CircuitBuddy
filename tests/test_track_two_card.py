"""Track 2 shares the revision-checked simulator card with the other Buddy parts."""
import tempfile
import unittest
from urllib.error import HTTPError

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
        song = dict(backbeat(), trackTwo=dict(engine="Bass", cutoff=73))
        invalid = [None, "Bass", [], {}, {"engine": "Bass"}, {"cutoff": 73},
                   dict(engine="Organ", cutoff=73), dict(engine="Bass", cutoff=73, level=64)]
        invalid.extend(dict(engine="Bass", cutoff=value) for value in (-1, 128, True, 0.5, "73"))
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            call(url, dict(revision=0, pattern=song))
            for track in invalid:
                with self.subTest(track=track), self.assertRaises(HTTPError) as bad:
                    call(url, dict(revision=1, pattern=dict(song, trackTwo=track)))
                self.assertEqual(bad.exception.code, 400)
            self.assertEqual(call(url), dict(pattern=song, revision=1, recovered=False))
