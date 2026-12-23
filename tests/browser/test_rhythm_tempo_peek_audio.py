"""Long Tempo reveals a read-only BPM display without leaving the performance view."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST") == "1", "opt-in Chromium Rhythm")
class TempoPeek(unittest.TestCase):
    def test_hold_tempo_preserves_grid_effect_and_transport(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            initial=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,args=["--mute-audio"]) as browser:
                page=browser.new_page()

                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                      window.tempoPeekProbe={snapshot:()=>structuredClone({view,steps,tracks,clock:clock!==null,active:gridFamilies.map(f=>f.activePad),bpm:bpm()})};
                    """)

                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 1")
                page.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True).click()
                fx=page.locator("#fxpad")
                fx.locator("[data-pad='16']").click()
                gater=fx.locator("[data-pad='17']")
                gater.click()
                expect(gater).to_have_attribute("aria-pressed","true")
                page.locator("#play").click()
                before=page.evaluate("tempoPeekProbe.snapshot()")
                key=page.locator("#tempoKey")
                key.hover()
                page.mouse.down()
                preview=page.locator("#tempoPeekGrid")
                expect(preview).to_be_visible()
                expect(preview).to_have_attribute("aria-label","Tempo 120 BPM")
                expect(fx).to_be_hidden()
                page.wait_for_timeout(650)
                self.assertEqual(page.evaluate("tempoPeekProbe.snapshot()"),before)
                page.mouse.up()
                expect(preview).to_be_hidden()
                expect(fx).to_be_visible()
                expect(gater).to_have_attribute("aria-pressed","true")
                self.assertEqual(page.evaluate("tempoPeekProbe.snapshot()"),before)
                # A keyboard hold that loses focus cancels the preview.
                key.focus()
                page.keyboard.down("Space")
                expect(preview).to_be_visible()
                page.locator("#play").focus()
                expect(preview).to_be_hidden()
                page.keyboard.up("Space")
                self.assertEqual(page.evaluate("tempoPeekProbe.snapshot()"),before)
                expect(fx).to_be_visible()
                key.hover()
                page.mouse.down()
                expect(preview).to_be_visible()
                key.dispatch_event("pointercancel",{"pointerId":1})
                expect(preview).to_be_hidden()
                page.mouse.up()
                self.assertEqual(page.evaluate("tempoPeekProbe.snapshot()"),before)
                self.assertEqual(call(url)["pattern"],initial)
                # Short activation still switches to the normal Tempo editor.
                key.click()
                expect(preview).to_be_hidden()
                expect(page.locator("#grid")).to_have_attribute("aria-label","Tempo 120 BPM")
                self.assertEqual(page.evaluate("tempoPeekProbe.snapshot().view"),"Tempo")
                expect(page.locator("#play")).to_have_accessible_name("Stop")
                page.locator("#play").click()
                # A momentary tempo check must not seal an active Mixer take.
                page.locator("#mixerKey").click()
                record=page.locator("#recordOrgan")
                record.click()
                page.locator("#play").click()
                page.get_by_label("Track 1 level",exact=True).fill("65")
                expect(record).to_have_attribute("aria-pressed","true")
                key.hover()
                page.mouse.down()
                expect(preview).to_be_visible()
                page.wait_for_timeout(650)
                expect(record).to_have_attribute("aria-pressed","true")
                page.mouse.up()
                expect(preview).to_be_hidden()
                expect(record).to_have_attribute("aria-pressed","true")
                page.locator("#play").click()
                self.assertEqual(call(url)["pattern"],initial)
