"""Full lab saves and standalone Rings edits share the simulated card revision."""
from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest
from urllib.error import HTTPError

from test_rings_project import rings
from test_song_simulator import backbeat, call, running


def lane(pitch):
    return dict(length=16, notes=[dict(step=3, pitch=pitch, gate=4, velocity=90)], level=70, base=60)


class LabRingsCard(unittest.TestCase):
    def test_checked_snapshot_round_trip_preserve_and_clear(self):
        song = backbeat()
        with tempfile.TemporaryDirectory() as card:
            with running(card) as url:
                full = dict(song, rings=lane(60))
                self.assertEqual(call(url, dict(pattern=full, revision=0)), {"revision": 1})
            with running(card) as url:
                self.assertEqual(call(url), dict(pattern=full, revision=1, recovered=False))
                # An older lab posts a stale Rings copy; a checked kit-only update omits it.
                call(url, dict(song, rings=lane(72)))
                call(url, dict(revision=2, pattern=dict(song, bpm=115)))
                self.assertEqual(rings(url)["pattern"], dict(full, bpm=115))
                call(url, dict(revision=3, pattern=dict(song, rings=None)))
            with running(card) as url:
                self.assertEqual(rings(url), dict(pattern=song, revision=4, recovered=False))

    def test_concurrent_main_and_standalone_save_only_one_revision(self):
        song = backbeat()
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            call(url, song)
            main_edit = dict(pattern=dict(song, bpm=115, rings=lane(60)), revision=1)
            part_edit = dict(revision=1, rings=lane(72), hits=[[0, 6, True]])
            with ThreadPoolExecutor(2) as pool:
                writes = [pool.submit(call, url, main_edit), pool.submit(rings, url, part_edit)]
                results = []
                for write in writes:
                    try:
                        results.append(write.result()["revision"])
                    except HTTPError as exc:
                        results.append(exc.code)
            self.assertCountEqual(results, [2, 409])
            if results[0] == 2:
                expected = main_edit["pattern"]
            else:
                expected = dict(song, rings=part_edit["rings"])
                expected["steps"][6]["on"] = True
            self.assertEqual(call(url), dict(pattern=expected, revision=2, recovered=False))

    def test_invalid_revision_or_lane_leaves_previous_project(self):
        song = backbeat()
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            call(url, song)
            for wrapped in [dict(pattern=song), dict(pattern=song, revision=True),
                            dict(pattern=song, revision=-1), dict(pattern=None, revision=1),
                            dict(pattern=dict(song, engine="Rings"), revision=1),
                            dict(pattern=dict(song, rings=dict(lane(60), level=101)), revision=1)]:
                with self.subTest(revision=wrapped.get("revision")), self.assertRaises(HTTPError) as fail:
                    call(url, wrapped)
                self.assertEqual(fail.exception.code, 400)
            self.assertEqual(call(url), dict(pattern=song, revision=1, recovered=False))
