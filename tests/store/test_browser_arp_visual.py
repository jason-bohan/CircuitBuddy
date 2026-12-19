"""Check the same local ARP display in the lab, its FM-1, and the pop-out."""
import os
import tempfile
import unittest

from test_song_simulator import running


@unittest.skipUnless(os.getenv("CB_BROWSER_ARP_TEST"), "Set CB_BROWSER_ARP_TEST for Chromium")
class BrowserArpVisual(unittest.TestCase):
    def test_local_modes_and_timing_in_all_three_views(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw, \
                pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
            page = browser.new_page()
            page.goto(url + "/?engine=wts")
            fm = page.frame_locator("#fm")
            fm.get_by_role("button", name="ARP", exact=True).click()
            with page.expect_popup() as opened:
                page.locator("#pop").click()
            popup = opened.value
            # A new popout connects to the existing lab, rather than loading the bare FM-1 URL.
            popup.get_by_role("button", name="ARP", exact=True).click()
            displays = (page.locator("#enlargedDisplay"), fm.get_by_role("img", name="FM-1 instrument display"),
                        popup.get_by_role("img", name="FM-1 instrument display"))
            expected = ("off", "0,1,2,3,0,1,2,3", "3,2,1,0,3,2,1,0", "0,1,2,3,2,1,0,1")
            for i, order in enumerate(expected):
                if i:
                    knob_face = fm if i != 2 else popup
                    knob_face.get_by_label("velocity", exact=True).press("ArrowUp")
                expect(page.locator("#arpMode")).to_have_value(str(i))
                for lcd in displays:
                    expect(lcd).to_contain_text("FM-1 · LOCAL ARP")
                    expect(lcd).to_contain_text("ORDER PREVIEW")
                    expect(lcd).to_contain_text("1/16 FIXED")
                    expect(lcd).to_contain_text("72%")
                    expect(lcd.locator("[data-arp-preview]")).to_have_attribute("data-arp-preview", order)
            popup.get_by_role("button", name="HOME", exact=True).click()
            expect(page.locator("#arpControl")).to_be_hidden()
