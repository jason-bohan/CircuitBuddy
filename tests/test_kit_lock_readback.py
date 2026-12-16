"""Browser rehearsal for the kit hit editor's visible parameter readback."""
import os
import tempfile
import unittest

from test_song_simulator import running


@unittest.skipUnless(os.getenv("CB_BROWSER_KIT_TEST"), "Set CB_BROWSER_KIT_TEST for Chromium")
class KitLockReadback(unittest.TestCase):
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
