import copy
import os
import tempfile
import unittest
from contextlib import ExitStack

from test_bloom_loop_slide import call, check_slide_laps, fixture, observe_playback, running

VIEW = "/?pattern=buddy-backbeat&card=sim&keys=pressure-bloom&view=motion"


def move_slide(page, url, capture=None):
    from playwright.sync_api import expect

    page.goto(url + VIEW)
    expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat", timeout=20000)
    fm = page.frame_locator("#fm")
    screen = fm.locator("[data-pad-motion]")
    position = screen.locator("[data-position]")
    expect(position).to_have_text("11 → 11 · 1.20 s")
    page.locator("#play").press("Enter")
    page.wait_for_function("window.hits?.length")
    stops = page.evaluate("stops")
    expect(screen.locator("[data-head]")).to_have_attribute("visibility", "visible")
    turn = fm.get_by_label("Motion destination", exact=True)
    for _ in range(2):
        turn.press("ArrowUp")
    expect(position).to_have_text("11 → 13 · 1.20 s")
    if capture:
        screen.screenshot(path=capture)
    page.locator("#gateKey").press("Enter")
    expect(position).to_have_text("13 → 13 · 1.20 s")
    expect(screen.locator('[data-motion-lane="slides"] circle')).to_have_count(3)
    expect(page.locator("#recordOrgan")).to_have_attribute("aria-pressed", "false")
    page.locator("#panelSave").press("Enter")
    expect(page.locator("#status")).to_contain_text("Saved Buddy Backbeat")
    expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
    assert page.evaluate("stops") == stops


def check_reloaded_audio(page):
    from playwright.sync_api import expect

    page.reload()
    expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat", timeout=20000)
    expect(page.frame_locator("#fm").locator("[data-position]")).to_have_text("13 → 13 · 1.20 s")
    page.locator("#play").press("Enter")
    page.wait_for_function("window.hits?.length")
    check_slide_laps(page,[0,4,10,11,12,14],[9600,28800,28800,28800,57600,57600])
    page.locator("#play").press("Enter")


@unittest.skipUnless(os.getenv("CB_BROWSER_AFTERGLOW_TEST"), "Enable the Pressure Bloom browser suite")
class SlideEdit(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import sync_playwright

        stack = ExitStack()
        self.addCleanup(stack.close)
        card = stack.enter_context(tempfile.TemporaryDirectory())
        self.url = stack.enter_context(running(card))
        self.song = fixture()
        self.song["padRegions"][0]["slides"] = {"0":9600,"4":28800,"10":57600}
        call(self.url, dict(revision=0, pattern=self.song))
        pw = stack.enter_context(sync_playwright())
        browser = stack.enter_context(pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None))
        self.page = browser.new_page()
        observe_playback(self.page)

    def test_move_while_playing_then_reload_and_listen(self):
        move_slide(self.page, self.url)
        expected = copy.deepcopy(self.song)
        lane = expected["padRegions"][0]["slides"]
        lane["12"] = lane.pop("10")
        saved = call(self.url)["pattern"]
        for key, value in expected.items():
            self.assertEqual(saved[key], value, key)
        check_reloaded_audio(self.page)

    def test_rhythm_panel_edits_chosen_take_and_points(self):
        from playwright.sync_api import expect

        page = self.page
        page.goto(self.url + VIEW)
        expect(page.locator("#status")).to_contain_text("Loaded Buddy Backbeat", timeout=20000)
        knob = lambda name: page.get_by_role("slider", name="Motion "+name, exact=True)
        fm = page.frame_locator("#fm")
        knob("Take").fill("2")
        page.locator("#second").press("Enter")
        expect(knob("Take")).to_have_value("1")
        page.locator("#first").press("Enter")
        expect(knob("Take")).to_have_value("2")
        knob("Lane").fill("0")
        knob("Point step").fill("4")
        for name, value in (("Loop slide","30"),("Cutoff","61"),("Resonance","52"),("Bloom","77")):
            knob(name).fill(value)
        knob("Destination").fill("7")
        page.locator("#duplicateKey").press("Enter")
        expect(fm.locator("[data-position]")).to_have_text("8 → 8 · 77%")
        page.locator("#clearKey").press("Enter")
        page.locator("#panelSave").press("Enter")
        expect(page.locator("#status")).to_contain_text("Saved Buddy Backbeat")
        saved = call(self.url)["pattern"]
        for key, val in (("cutoff",61),("resonance",52),("bloom",77)):
            self.assertEqual(saved["padMotion"][key]["4"], val)
        self.assertNotIn("7",saved["padMotion"]["bloom"])
        self.assertEqual(saved["padRegions"][2]["slides"], {"0":9600,"4":83520})
        self.assertEqual(saved["padRegions"][0], self.song["padRegions"][0])
        page.locator("#sampleRecKey").press("Enter")
        expect(fm.locator("[data-pad-editor]")).to_be_visible()
        page.locator("#patternSettingsKey").press("Enter")
        expect(fm.locator("[data-pad-motion]")).to_be_visible()
        page.locator("#patternSettingsKey").press("Enter")
        expect(fm.locator("[data-pad-motion]")).to_have_count(0)
