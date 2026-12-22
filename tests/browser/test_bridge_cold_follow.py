"""A saved browser binding cannot establish the Rhythm's live project on cold open."""
import json
import os
import re
import tempfile
import unittest

from test_bridge_reconnect_clear_chain import CARD, MIDI, slots
from test_song_simulator import running


@unittest.skipUnless(os.getenv("CB_BROWSER_BRIDGE_CLEAR_TEST"), "opt-in Chromium bridge test")
class BridgeColdFollow(unittest.TestCase):
    def test_saved_binding_remains_unconfirmed_through_first_drum_tap(self):
        from playwright.sync_api import expect, sync_playwright

        with (
            tempfile.TemporaryDirectory() as card,
            running(card) as url,
            sync_playwright() as pw,
            pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser,
        ):
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            a = json.dumps(slots(60))
            b = json.dumps(slots(72))
            page.add_init_script(f"""({MIDI})();
              localStorage.setItem("circuitbuddy.rhythm.followProject",JSON.stringify({{pack:4,project:0}}));
              localStorage.setItem("CircuitBuddy.Slots.4.0",{json.dumps(a)});
              localStorage.setItem("CircuitBuddy.Slots.4.1",{json.dumps(b)});
            """)
            page.route(re.compile(r".*/rhythm-sample\.js$"), lambda route: route.fulfill(
                content_type="application/javascript", body=CARD))
            page.goto(url + "/rhythm-samples.html?track-two=off")
            page.get_by_role("button", name="Connect FM-1 bridge").click()
            expect(page.get_by_role("button", name="Disconnect bridge")).to_be_visible()
            badge = page.locator("#followBadge")
            clear = page.get_by_role("button", name="Clear Buddy patterns")
            expect(badge).to_contain_text("Not following")
            expect(clear).to_be_disabled()
            page.evaluate("reconnectClearRig.trackOne()")
            page.get_by_text("Rhythm kit · up to eight tracks", exact=True).click()
            project = page.locator("#kitProject")
            follow = page.get_by_role("button", name="Follow drum waveforms")
            expect(project.locator("option")).to_have_count(3)
            expect(project).to_have_value("")
            expect(follow).to_be_disabled()
            self.assertEqual(page.evaluate("reconnectClearRig.reads"), [])
            self.assertFalse(page.evaluate("reconnectClearRig.toFm.some(d=>d[4]===80)"))
            self.assertEqual(page.evaluate('localStorage.getItem("CircuitBuddy.Slots.4.0")'), a)
            project.select_option("1")
            follow.click()
            expect(badge).to_have_text("Following Pack 5 · Project 2")
            expect(clear).to_be_enabled()
            self.assertEqual(page.evaluate("reconnectClearRig.reads"), [[4, 1]])
            self.assertEqual(page.evaluate('localStorage.getItem("CircuitBuddy.Slots.4.0")'), a)
            self.assertEqual(errors, [])
