"""Browser rehearsal for the kit hit editor's visible parameter readback."""
import os
import tempfile
import unittest

from test_song_simulator import running


@unittest.skipUnless(os.getenv("CB_BROWSER_KIT_TEST"), "Set CB_BROWSER_KIT_TEST for Chromium")
class KitLockReadback(unittest.TestCase):
    def test_clear_one_parameter_while_looping_and_recall_neighbors(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None) as browser:
                page = browser.new_page()
                page.goto(url + "/rhythm-samples.html#polyKit")
                page.locator("#simulateKit").click()
                hold = page.locator("#kitHold")
                step = page.locator("#kitStep")
                loop = page.locator("#kitLoop")
                parameters = {"Start": ("End", 127, 0), "Cutoff": ("Home", 0, 127),
                              "Drive": ("End", 127, 0)}

                # Three adjacent hits start with identical explicit locks.
                for index in range(3):
                    step.select_option(index=index)
                    page.locator("#kitToggle").click()
                    hold.check()
                    for name, (key, _, _) in parameters.items():
                        page.get_by_role("slider", name=name).press(key)

                def check_hit(index, cleared):
                    step.select_option(index=index)
                    hold.check()
                    for name, (_, value, base) in parameters.items():
                        readout = page.locator("#kit" + name + "Readout")
                        clear = page.get_by_role("button", name=f"Clear {name} lock")
                        if name == cleared:
                            expect(readout).to_have_text(f"Inherited {base}")
                            expect(clear).to_be_disabled()
                        else:
                            expect(readout).to_have_text(f"Locked {value} · Base {base}")
                            expect(clear).to_be_enabled()

                loop.click()
                for index, name in enumerate(parameters):
                    check_hit(index, None)
                    page.get_by_role("button", name=f"Clear {name} lock").click()
                    check_hit(index, name)
                    expect(loop).to_have_text("Stop simulator loop")

                page.locator("#kitSave").click()
                page.reload()
                page.locator("#simulateKit").click()
                page.locator("#kitLoad").click()
                for index, name in enumerate(parameters):
                    check_hit(index, name)

    def test_zero_lock_base_independence_and_clear_after_reopen(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None) as browser:
                page = browser.new_page()
                page.goto(url + "/rhythm-samples.html#polyKit")
                page.locator("#simulateKit").click()
                scope = page.locator("#kitEditScope")
                drive = page.get_by_role("slider", name="Drive")
                cutoff = page.get_by_role("slider", name="Cutoff")
                hold = page.locator("#kitHold")
                step = page.locator("#kitStep")
                toggle = page.locator("#kitToggle")

                expect(scope).to_have_text("Sound 1 · Base settings")
                expect(page.locator("#kitStartReadout")).to_have_text("Base 0")
                drive.focus()
                drive.press("End")
                expect(page.locator("#kitDriveReadout")).to_have_text("Base 127")
                toggle.click()
                hold.check()
                expect(page.locator("#kitDriveReadout")).to_have_text("Inherited 127")
                drive.press("Home")
                cutoff.press("Home")
                expect(page.locator("#kitDriveReadout")).to_have_text("Locked 0 · Base 127")
                expect(page.locator("#kitCutoffReadout")).to_have_text("Locked 0 · Base 127")
                expect(page.locator("#kitStartReadout")).to_have_text("Inherited 0")

                # Changing the base to match the lock must keep the explicit lock visible.
                hold.uncheck()
                drive.press("Home")
                step.select_option(index=8)
                toggle.click()
                hold.check()
                expect(scope).to_have_text("Step 9 · Sound 1")
                expect(page.locator("#kitDriveReadout")).to_have_text("Inherited 0")
                expect(page.locator("#kitClearLocks")).to_be_disabled()
                step.select_option(index=0)
                hold.check()
                expect(page.locator("#kitDriveReadout")).to_have_text("Locked 0 · Base 0")

                page.locator("#kitSave").click()
                page.reload()
                page.locator("#simulateKit").click()
                page.locator("#kitLoad").click()
                hold.check()
                expect(scope).to_have_text("Step 1 · Sound 1")
                expect(page.locator("#kitDriveReadout")).to_have_text("Locked 0 · Base 0")
                page.locator("#kitClearDrive").click()
                expect(page.locator("#kitDriveReadout")).to_have_text("Inherited 0")
                expect(page.locator("#kitCutoffReadout")).to_have_text("Locked 0 · Base 127")
                expect(page.locator("#kitClearDrive")).to_be_disabled()
                page.locator("#kitClearLocks").click()
                expect(page.locator("#kitCutoffReadout")).to_have_text("Inherited 127")

                # Crossing to a different finger sound cannot leave a previous hit held.
                page.locator("#fingerGrid button").nth(1).click()
                expect(hold).not_to_be_checked()
                expect(scope).to_have_text("Sound 2 · Base settings")
                page.locator("#kitSound").select_option(index=0)
                hold.check()
                toggle.click()
                expect(hold).not_to_be_checked()
                expect(scope).to_have_text("Sound 1 · Base settings")
                expect(page.locator("#kitClearLocks")).to_be_disabled()
