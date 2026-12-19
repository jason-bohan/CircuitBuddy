import json
import os
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from test_song_simulator import backbeat, call, running, sim


class SimulatorPacks(unittest.TestCase):
    def seed(self, card, url):
        call(url, dict(revision=0, pattern=backbeat()))
        second = dict(sim.IDENTITY, pack="01_After Hours", project=2)
        song = backbeat()
        song["bpm"] = 92
        sim.project_store.save(Path(card) / second["pack"] / "Night Shift", song, second)
        return song

    def test_catalog_and_isolated_saves(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            song = self.seed(card, url)
            with urlopen(url + "/api/simulator/packs") as response:
                rows = json.load(response)
            self.assertEqual([(x["pack"], x["slot"]) for x in rows], [("00_Buddy", 1), ("01_After Hours", 2)])
            other = url + sim.API + "?" + urlencode(dict(pack="01_After Hours", project="Night Shift"))
            with urlopen(other) as response:
                self.assertEqual(json.load(response)["pattern"]["bpm"], 92)
            song["bpm"] = 93
            with urlopen(Request(other, data=json.dumps(dict(revision=1, pattern=song)).encode(),
                                 headers={"Content-Type":"application/json"})) as response:
                self.assertEqual(json.load(response)["revision"], 2)
            self.assertEqual(call(url)["revision"], 1)
            with self.assertRaises(HTTPError) as err:
                urlopen(url + sim.API + "?pack=missing&project=Night")
            self.assertEqual(err.exception.code, 404)

    @unittest.skipUnless(os.getenv("CB_BROWSER_AFTERGLOW_TEST"), "Enable browser checks")
    def test_panel_opens_pack_and_project_from_card(self):
        from playwright.sync_api import sync_playwright, expect
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw, \
                pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                   executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
            self.seed(card, url)
            page=browser.new_page()
            page.goto(url+"/?pattern=buddy-backbeat&card=sim&keys=drums&view=kit-grid")
            expect(page.locator("#status")).to_contain_text("revision 1")
            page.locator("#projects").click(modifiers=["Shift"])
            grid=page.locator("#grid")
            grid.get_by_role("button",name="01_After Hours",exact=True).click()
            expect(page.locator("#viewInfo")).to_contain_text("01_After Hours")
            page.locator("#play").click()
            expect(page.locator("#status")).to_contain_text("Loaded Night Shift")
            expect(page.locator("#tempo")).to_have_value("92")
            page.locator("#projects").click()
            grid.get_by_role("button",name="Night Shift",exact=True).click()
            expect(page.locator("#viewInfo")).to_contain_text("Buddy Grid")
            expect(page.locator("#status")).to_contain_text("Loaded Night Shift")
            self.assertEqual(call(url)["revision"], 1)
