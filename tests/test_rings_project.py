"""Rings shares the Buddy project card with Organ and the drum kit."""
import json
import tempfile
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from test_song_simulator import backbeat, call, running, sim


def rings(url, edit=None):
    req = Request(url + sim.RINGS_API, data=None if edit is None else json.dumps(edit).encode(),
                  headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=5) as response:
        return json.load(response)


class RingsCard(unittest.TestCase):
    def test_shared_project_reload_and_stale_edit(self):
        song = backbeat()
        notes = [dict(step=step, pitch=pitch, gate=gate, velocity=98)
                 for step, chord in [(0, (60, 64, 67)), (8, (62, 65, 69))]
                 for gate, pitch in enumerate(chord, 1)]
        lane = dict(length=16, notes=notes, level=73, base=60)
        with tempfile.TemporaryDirectory() as card:
            with running(card) as url:
                self.assertEqual(rings(url)["revision"], 0)
                call(url, song)
                edit = dict(revision=1, hits=[[0, 6, True]], rings=lane)
                self.assertEqual(rings(url, edit)["revision"], 2)
                with self.assertRaises(HTTPError) as stale:
                    rings(url, edit)
                self.assertEqual(stale.exception.code, 409)
                with self.assertRaises(HTTPError) as invalid:
                    rings(url, dict(edit, revision=2, rings=dict(lane, notes=notes+notes)))
                self.assertEqual(invalid.exception.code, 400)
            with running(card) as url:
                song["steps"][6]["on"] = True
                self.assertEqual(rings(url)["pattern"], dict(song, rings=lane))
                song["bpm"] = 111
                call(url, song)
                self.assertEqual(rings(url)["pattern"], dict(song, rings=lane))
