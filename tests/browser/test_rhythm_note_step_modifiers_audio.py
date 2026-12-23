"""Step modifiers in stock Note and Slice Note never play a lower-row sound."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class NoteStepModifiers(unittest.TestCase):
    def test_keyboard_note_step_modifiers(self):
        self.exercise_note(False)

    def test_slice_note_step_modifiers(self):
        self.exercise_note(True)

    def exercise_note(self, sliced):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card, url)
            initial = call(url)
            pattern = initial["pattern"]
            pattern.update(engine="WTS", patternLength=16)
            pattern["tracks"][2]["stockStepLength"] = 16
            if sliced:
                pattern["tracks"][2].update(sampleNoteMode="slice", sampleSliceCount=4)
            source = {"on": True, "velocity": 75, "repeats": 2, "gate": 3,
                      "stockMacroAutomation": {"0": 127}, "stockMixerAutomation": {"pan": -30},
                      **({"sampleSlice": {"index": 2, "count": 4}} if sliced else {"samplePitch": 7})}
            pattern["steps"][128] = source
            pattern["steps"][129] = {"on": True, "velocity": 82, "repeats": 1}
            pattern["steps"][130] = {"on": True, "velocity": 88, "repeats": 1}
            call(url, {"revision": initial["revision"], "pattern": pattern})
            saved = call(url)["pattern"]

            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()

                def instrument(route):
                    response = route.fetch()
                    route.fulfill(response=response, body=response.text() + """
                      const hits=[],drum=rig.drum.bind(rig);
                      rig.drum=(...args)=>{hits.push(args[4]);return drum(...args);};
                      window.noteModsProbe=()=>structuredClone({steps,tracks,hits});
                    """)

                page.route("**/lab.js", instrument)
                page.goto(url + "/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.locator("#bank button").nth(2).click()
                page.locator("#seqView").click()
                grid = page.get_by_role("group", name="Slice Note pads" if sliced else "Stock Note keyboard")
                expect(grid).to_be_visible()
                attr = "data-slice-step" if sliced else "data-note-step"
                first, dest, erase = [grid.locator(f'[{attr}="{i}"]') for i in range(3)]
                lower = grid.get_by_role("button", name="Slice 2" if sliced else "Play G4", exact=True)
                expect(lower).to_have_attribute("aria-pressed", "false")
                duplicate = page.get_by_role("button", name="Duplicate steps", exact=True)
                clear = page.get_by_role("button", name="Clear next step", exact=True)
                duplicate.click()
                expect(duplicate).to_have_attribute("aria-pressed", "true")
                first.press("Enter")
                expect(first).to_have_attribute("data-copy", "true")
                self.assertIn("rgb(120, 239, 139)", first.evaluate("(p)=>getComputedStyle(p).boxShadow"))
                lower.click()
                expect(lower).to_have_attribute("aria-pressed", "false")
                dest.click()
                page.keyboard.press("Escape")
                expect(first).to_have_attribute("data-copy", "false")
                clear.click()
                lower.press("Enter")
                expect(clear).to_have_attribute("aria-pressed", "true")
                expect(lower).to_have_attribute("aria-pressed", "false")
                erase.click()
                expect(clear).to_have_attribute("aria-pressed", "false")
                # The physical modifier is also silent; releasing it clears the cue.
                physical = page.locator("#duplicateKey")
                physical.hover()
                page.mouse.down()
                first.press("Enter")
                expect(first).to_have_attribute("data-copy", "true")
                lower.press("Enter")
                page.mouse.up()
                expect(first).to_have_attribute("data-copy", "false")
                expected = saved["steps"].copy()
                expected[129] = source
                expected[130] = {"on": False, "velocity": 96, "repeats": 1}
                actual = page.evaluate("noteModsProbe()")
                self.assertEqual(actual["steps"], expected)
                self.assertEqual(actual["tracks"], saved["tracks"])
                self.assertEqual(actual["hits"], [])
                self.assertEqual(call(url)["pattern"], saved)
                page.locator("#save").click()
                expect(page.locator("#status")).to_contain_text("revision 3")
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(page.evaluate("noteModsProbe().steps"), expected)
