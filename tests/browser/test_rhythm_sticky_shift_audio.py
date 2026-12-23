"""Stock Setup's Sticky Shift changes only the panel input mode."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class StickyShift(unittest.TestCase):
    def test_setup_toggle_persists_without_saving_or_starting_transport(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            before=call(url)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 1")
                shift=page.locator("#shiftKey")
                save=page.locator("#panelSave")
                play=page.locator("#play")
                mixer=page.locator("#mixerKey")
                shift.click()
                expect(shift).to_have_attribute("aria-pressed","false")
                save.click(modifiers=["Shift"])
                expect(page.locator("#viewInfo")).to_contain_text("Setup · Sticky Shift Off")
                expect(page.locator("#grid button:disabled")).to_have_count(31)
                expect(play).to_have_attribute("aria-label","Exit Setup")
                expect(shift).to_have_attribute("data-setup-sticky","off")
                shift.click()
                expect(shift).to_have_attribute("data-setup-sticky","on")
                expect(page.locator("#viewInfo")).to_contain_text("Sticky Shift On")
                page.locator("#sampleKey").click()
                expect(page.locator("#viewInfo")).to_contain_text("Setup")
                play.click()
                expect(play).to_have_attribute("aria-label","Play")
                expect(shift).to_have_attribute("aria-pressed","false")
                shift.click()
                expect(shift).to_have_attribute("aria-pressed","true")
                mixer.click()
                expect(page.locator("#fxpad")).to_be_visible()
                expect(shift).to_have_attribute("aria-pressed","true")
                shift.click()
                expect(shift).to_have_attribute("aria-pressed","false")
                self.assertEqual(call(url),before)
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 1")
                shift.click()
                expect(shift).to_have_attribute("aria-pressed","true")
                save.click()
                expect(page.locator("#viewInfo")).to_contain_text("Sticky Shift On")
                shift.click()
                expect(shift).to_have_attribute("data-setup-sticky","off")
                play.click()
                shift.click()
                expect(shift).to_have_attribute("aria-pressed","false")
                expect(play).to_have_attribute("aria-label","Play")
                self.assertEqual(call(url),before)
                play.click()
                expect(play).to_have_attribute("aria-label","Stop")
                save.click(modifiers=["Shift"])
                expect(play).to_have_attribute("aria-label","Exit Setup")
                play.click()
                expect(play).to_have_attribute("aria-label","Stop")
                play.click()
                expect(play).to_have_attribute("aria-label","Play")
                self.assertEqual(call(url),before)

    def test_setup_pad24_dims_only_stock_grid_and_persists_separately(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            before=call(url)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 1")
                save,play=page.locator("#panelSave"),page.locator("#play")
                board=page.locator(".rhythm-case")
                save.click(modifiers=["Shift"])
                brightness=page.locator("[data-setup-brightness]")
                expect(brightness).to_have_accessible_name("Pad 24 · Grid brightness Full")
                expect(brightness).to_have_attribute("aria-pressed","false")
                expect(page.locator("#grid")).to_have_css("filter","none")
                brightness.click()
                expect(brightness).to_have_accessible_name("Pad 24 · Grid brightness Half")
                expect(page.locator("#grid")).to_have_css("filter","brightness(0.5)")
                expect(board).to_have_css("filter","none")
                play.click()
                page.locator("#sampleKey").click()
                expect(page.locator("#grid")).to_have_css("filter","brightness(0.5)")
                expect(play).to_have_attribute("aria-label","Play")
                self.assertEqual(call(url),before)
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 1")
                expect(board).to_have_attribute("data-stock-pad-dimmed","true")
                save.click(modifiers=["Shift"])
                expect(brightness).to_have_accessible_name("Pad 24 · Grid brightness Half")
                brightness.press("Enter")
                expect(brightness).to_have_accessible_name("Pad 24 · Grid brightness Full")
                expect(page.locator("#grid")).to_have_css("filter","none")
                play.click()
                self.assertEqual(call(url),before)
