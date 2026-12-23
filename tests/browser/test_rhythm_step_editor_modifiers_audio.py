"""Clear/Duplicate step gestures work in each stock step editor without audition."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class StepEditorModifiers(unittest.TestCase):
    def test_four_editors_copy_and_clear_complete_steps_save_and_play(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card, url)
            before = call(url)
            pattern = before["pattern"]
            pattern.update(engine="WTS", bpm=240, patternLength=16)
            pattern["tracks"][0].update(stockStepLength=16, stockStart=0, stockEnd=15)
            pattern["steps"] = [{"on": False, "velocity": 96, "repeats": 1} for _ in range(512)]
            source = {"on": True, "velocity": 83, "repeats": 1, "gate": 3, "microSteps": 5,
                      "sampleFlip": 1, "samplePitch": 7, "stockMacroAutomation": {"0": 127},
                      "stockMixerAutomation": {"pan": -30, "delay": 30}}
            pattern["steps"][0] = source
            for col in range(1, 9):
                pattern["steps"][col] = {"on": True, "velocity": 40 + col, "repeats": 1}
            pattern["steps"][64] = {"on": True, "velocity": 77, "repeats": 1}
            pattern["fxRack"] = {"effect": "tape", "bypass": False, "mix": 100, "activeControl": "drive",
                                 "chorus": {"mode": 0, "tone": 70}, "tape": {"drive": 34, "wow": 29, "flutter": 15}}
            pattern["fxLocks"] = [{"track": 0, "step": 0, "effect": "tape", "params": {"drive": 77}},
                                  {"track": 0, "step": 1, "effect": "tape", "params": {"wow": 55}},
                                  {"track": 1, "step": 0, "effect": "tape", "params": {"drive": 13}}]
            call(url, {"revision": before["revision"], "pattern": pattern})
            original = call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()

                def instrument(route):
                    response = route.fetch()
                    route.fulfill(response=response, body=response.text() + """
                      const hits=[],drum=rig.drum.bind(rig),played=[],resolve=FxLockStore.prototype.resolveStepSettings;
                      rig.drum=(...args)=>{hits.push({lane:args[4],sound:args[0],pitch:args[5]?.semitones,
                          tune:args[3][0],velocity:args[1]});return drum(...args);};
                      FxLockStore.prototype.resolveStepSettings=function(rack,track,step){
                        const value=resolve.call(this,rack,track,step);
                        if(clock!==null)played.push({track,step,drive:value.tape.drive});return value;
                      };
                      window.stepModsProbe={hits,played,snapshot:()=>structuredClone({steps,tracks,locks:fxLocks.snapshot()})};
                    """)

                page.route("**/lab.js", instrument)
                page.goto(url + "/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                physical_dup = page.locator("#duplicateKey")
                physical_clear = page.locator("#clearKey")
                shortcut_dup = page.get_by_role("button", name="Duplicate steps", exact=True)
                shortcut_clear = page.get_by_role("button", name="Clear next step", exact=True)

                for i, (button, shift, name) in enumerate([
                    ("#velocityKey", False, "Step Velocity"),
                    ("#gateKey", False, "Step Gate"),
                    ("#gateKey", True, "Micro Step"),
                    ("#patternSettingsKey", True, "Step Probability"),
                ]):
                    page.locator(button).click(modifiers=["Shift"] if shift else [])
                    grid = page.get_by_role("group", name=name, exact=True)
                    expect(grid).to_be_visible()
                    first = grid.get_by_role("button", name="Step 1", exact=True)
                    dest = grid.get_by_role("button", name=f"Step {2 + 2*i}", exact=True)
                    erase = grid.get_by_role("button", name=f"Step {3 + 2*i}", exact=True)
                    # Both ways of invoking Duplicate must copy the whole step, silently.
                    if i % 2 == 0:
                        physical_dup.hover()
                        page.mouse.down()
                        first.press("Enter")
                        dest.press("Enter")
                        self.assertEqual(page.evaluate(f"stepModsProbe.snapshot().steps[{1+2*i}]"), source)
                        expect(first).to_have_attribute("data-copy", "true")
                        self.assertEqual(first.evaluate("(p)=>getComputedStyle(p).outlineColor"), "rgb(140, 229, 166)")
                        grid.locator("button").nth(17).press("Enter")  # detail pad is not a copy destination
                        self.assertEqual(page.evaluate("stepModsProbe.snapshot().steps[0]"), source)
                        erase.press("Enter")
                        page.mouse.up()
                    else:
                        shortcut_dup.click()
                        first.click()
                        dest.click()
                        self.assertEqual(page.evaluate(f"stepModsProbe.snapshot().steps[{1+2*i}]"), source)
                        expect(first).to_have_attribute("data-copy", "true")
                        erase.click()
                        shortcut_dup.click()
                    expect(first).not_to_have_attribute("data-copy", "true")
                    if i % 2 == 0:
                        physical_clear.hover()
                        page.mouse.down()
                        erase.press("Enter")
                        page.mouse.up()
                    else:
                        shortcut_clear.click()
                        erase.click()
                    self.assertEqual(page.evaluate(f"stepModsProbe.snapshot().steps[{2+2*i}]"),
                                     {"on": False, "velocity": 96, "repeats": 1})
                    self.assertEqual(page.evaluate("stepModsProbe.hits.length"), 0)
                    lock = {"track": 0, "step": 1 + 2*i, "effect": "tape", "params": {"drive": 77}}
                    state = page.evaluate("stepModsProbe.snapshot()")
                    self.assertIn(lock, state["locks"])
                    self.assertFalse(any(x["track"] == 0 and x["step"] == 2 + 2*i for x in state["locks"]))

                final = page.evaluate("stepModsProbe.snapshot()")
                self.assertEqual(final["steps"][0], source)
                self.assertEqual(final["steps"][64:], original["steps"][64:])
                self.assertIn(original["fxLocks"][-1], final["locks"])
                self.assertEqual(final["tracks"], original["tracks"])
                page.locator("#patternSettingsKey").click()
                range_grid = page.get_by_role("group", name="Pattern Settings", exact=True)
                physical_clear.hover()
                page.mouse.down()
                range_grid.get_by_role("button", name="Step 3", exact=True).press("Enter")
                page.mouse.up()
                physical_dup.hover()
                page.mouse.down()
                range_grid.get_by_role("button", name="Step 2", exact=True).press("Enter")
                range_grid.get_by_role("button", name="Step 3", exact=True).press("Enter")
                page.mouse.up()
                self.assertEqual(page.evaluate("stepModsProbe.snapshot()"), final)
                self.assertEqual(call(url)["pattern"], original)
                page.locator("#save").click()
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["fxLocks"], final["locks"])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 3")
                page.locator("#play").click()
                page.wait_for_function("stepModsProbe.played.some(p=>p.track===0&&p.step===7)")
                page.locator("#play").click()
                played = page.evaluate("stepModsProbe.played")
                for step in (0, 1, 3, 5, 7):
                    self.assertIn({"track": 0, "step": step, "drive": .77}, played)
                actual = page.evaluate("stepModsProbe.hits.filter(h=>h.lane===0)")
                self.assertGreaterEqual(len(actual), 5)
                self.assertTrue(all(h["sound"] == 1 and h["pitch"] == 7 and h["tune"] == 127
                                    and h["velocity"] == 83 for h in actual))
