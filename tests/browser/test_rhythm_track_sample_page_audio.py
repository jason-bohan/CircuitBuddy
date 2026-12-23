"""Track Sample previews use reachable pages and restore prior selection on release."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class TrackSamplePage(unittest.TestCase):
    def test_hold_short_lane_from_long_lane_second_page(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card, url)
            before = call(url)
            pattern = before["pattern"]
            pattern.update(engine="WTS", patternLength=32)
            pattern["tracks"][0]["stockStepLength"] = 32
            pattern["tracks"][1]["stockStepLength"] = 16
            pattern["tracks"][2]["stockStepLength"] = 32
            pattern["steps"][16] = {"on": True, "velocity": 55, "repeats": 1}
            call(url, {"revision": before["revision"], "pattern": pattern})
            original = call(url)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()

                def instrument(route):
                    response = route.fetch()
                    route.fulfill(response=response, body=response.text() + """
                      window.trackPageProbe=()=>structuredClone({tr,page,selected,steps,tracks,view});
                    """)

                page.route("**/lab.js", instrument)
                page.goto(url + "/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                tracks = page.locator("#bank button")
                tracks.nth(0).click()
                grid = page.get_by_role("group", name="Rhythm Sample pads")
                expect(grid).to_be_visible()
                page_key = page.locator("#pageSelect")
                page_key.click()
                expect(page_key).to_have_attribute("data-step-page", "two")
                expect(grid.locator('[data-sample-step="17"]')).to_be_enabled()
                page.locator("#seqView").click()
                notes = page.get_by_role("group", name="Stock Note keyboard")
                expect(notes).to_be_visible()
                # Keep a real Note selection on the long lane's second page.
                prior = page.evaluate("trackPageProbe()")
                self.assertEqual(prior["page"], 2)

                tracks.nth(2).hover()
                page.mouse.down()
                expect(grid.get_by_role("button", name="Sample Hat", exact=True)).to_have_attribute("aria-pressed", "true")
                expect(grid.locator('[data-sample-step="17"]')).to_be_enabled()
                page.wait_for_timeout(550)
                page.mouse.up()
                expect(notes).to_be_visible()
                self.assertEqual(page.evaluate("trackPageProbe()"), prior)

                def short_preview():
                    expect(grid).to_be_visible()
                    expect(grid.get_by_role("button", name="Sample Snare", exact=True)).to_have_attribute("aria-pressed", "true")
                    expect(grid.locator('[data-sample-step="1"]')).to_be_enabled()
                    expect(grid.locator('[data-sample-step="16"]')).to_be_enabled()
                    expect(grid.locator('[data-sample-step="17"]')).to_have_count(0)
                    expect(page_key).to_have_attribute("data-step-page", "short")
                    selected = page.evaluate("trackPageProbe()")
                    self.assertEqual((selected["tr"], selected["page"]), (1, 0))
                    self.assertEqual(selected["tracks"][1]["stockStepLength"], 16)

                tracks.nth(1).hover()
                page.mouse.down()
                short_preview()
                page.wait_for_timeout(550)
                page.mouse.up()
                expect(notes).to_be_visible()
                self.assertEqual(page.evaluate("trackPageProbe()"), prior)

                tracks.nth(1).hover()
                page.mouse.down()
                short_preview()
                tracks.nth(1).dispatch_event("pointercancel", {"pointerId": 1})
                page.mouse.up()
                expect(notes).to_be_visible()
                self.assertEqual(page.evaluate("trackPageProbe()"), prior)

                # A short tap latches the now-usable Sample page, not the old Note editor.
                tracks.nth(1).click()
                short_preview()
                current = page.evaluate("trackPageProbe()")
                self.assertEqual(current["steps"], prior["steps"])
                self.assertEqual(current["tracks"], prior["tracks"])
                self.assertEqual(call(url), original)

    def test_sample_view_clear_duplicate_shortcuts_address_only_steps(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card, url)
            before = call(url)
            pattern = before["pattern"]
            pattern.update(engine="WTS", patternLength=32)
            pattern["tracks"][1]["stockStepLength"] = 32
            source = {"on": True, "velocity": 55, "repeats": 2, "gate": 3,
                      "sampleFlip": 2, "stockMacroAutomation": {"0": 100}}
            pattern["steps"][80] = source
            pattern["steps"][81] = {"on": True, "velocity": 81, "repeats": 1}
            pattern["steps"][84] = {"on": True, "velocity": 87, "repeats": 1}
            call(url, {"revision": before["revision"], "pattern": pattern})
            original = call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()

                def instrument(route):
                    response = route.fetch()
                    route.fulfill(response=response, body=response.text() + """
                      const hits=[],drum=rig.drum.bind(rig);
                      rig.drum=(...a)=>{hits.push(a[4]);return drum(...a);};
                      window.sampleModifierProbe=()=>structuredClone({steps,tracks,hits});
                    """)

                page.route("**/lab.js", instrument)
                page.goto(url + "/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.locator("#bank button").nth(1).click()
                grid = page.get_by_role("group", name="Rhythm Sample pads")
                expect(grid).to_be_visible()
                page.locator("#pageSelect").click()
                first = grid.locator('[data-sample-step="17"]')
                dest = grid.locator('[data-sample-step="18"]')
                erase = grid.locator('[data-sample-step="21"]')
                sample_choice = grid.locator('[data-sample-choice="0"]')
                duplicate = page.get_by_role("button", name="Duplicate steps", exact=True)
                clear = page.get_by_role("button", name="Clear next step", exact=True)
                duplicate.focus()
                page.keyboard.press("Space")
                expect(duplicate).to_have_attribute("aria-pressed", "true")
                first.press("Enter")
                expect(first).to_have_attribute("aria-label", "Hat step 17 · Copy source")
                sample_choice.click()  # Not a step destination and must not select or audition.
                expect(duplicate).to_have_attribute("aria-pressed", "true")
                dest.click()
                page.keyboard.press("Escape")
                expect(duplicate).to_have_attribute("aria-pressed", "false")
                clear.click()
                sample_choice.click()
                expect(clear).to_have_attribute("aria-pressed", "true")
                erase.click()
                expect(clear).to_have_attribute("aria-pressed", "false")
                cleared = {"on": False, "velocity": 96, "repeats": 1}
                state = page.evaluate("sampleModifierProbe()")
                expected = original["steps"].copy()
                expected[81] = source
                expected[84] = cleared
                self.assertEqual(state["steps"], expected)
                self.assertEqual(state["tracks"], original["tracks"])
                self.assertEqual(state["hits"], [])
                self.assertEqual(call(url)["pattern"], original)
                page.locator("#save").click()
                expect(page.locator("#status")).to_contain_text("revision 3")
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["steps"], expected)
                self.assertEqual(page.evaluate("sampleModifierProbe().steps"), expected)
