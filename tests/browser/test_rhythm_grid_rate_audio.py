"""Grid FX active macro pages, temporary rate and real wet audio."""
import math
import os
import struct
import tempfile
import unittest
import wave

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST")=="1","opt-in Chromium Rhythm test")
class RateControls(unittest.TestCase):
    def test_active_pages_edit_rate_without_editing_pack_or_mixer(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            # Remove the custom fixture to check the actual default pads.
            from pathlib import Path
            (Path(card)/"00_Buddy"/"sim-grid-fx.json").unlink()
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()
                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        window.rateProbe={
                          divisions:()=>[rig.gaterDivision,rig.repeatDivision],
                          async tone(){
                            await enable();const osc=rig.ctx.createOscillator(),gain=rig.ctx.createGain();
                            osc.frequency.value=750;gain.gain.value=.3;
                            osc.connect(gain).connect(rig.input);osc.start();this.osc=osc;
                          },
                          stop(){this.osc?.stop();}
                        };
                    """)
                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 1")
                shortcut=page.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True)
                shortcut.click()
                fx=page.locator("#fxpad")
                latch=fx.get_by_role("button",name="Pad 16 · Latch")
                gater=fx.get_by_role("button",name="Pad 27 · 1/16 Gater")
                repeat=fx.get_by_role("button",name="Pad 19 · 1/16 Beat Repeat")
                down=page.locator("#first")
                up=page.locator("#second")
                rate=page.get_by_label("Gater Rate",exact=True)
                triplets=page.get_by_label("Gater Triplets",exact=True)
                latch.click()
                gater.click()
                expect(rate).to_have_value("2")
                expect(triplets).to_have_value("0")
                self.assertEqual(fx.get_by_role("button",name="Pad 27 · 1/16 Gater").get_attribute("aria-pressed"),"true")
                triplets.press("End")
                expect(triplets).to_have_value("1")
                self.assertEqual(page.evaluate("rateProbe.divisions()[0]"),6)
                # Actual changed gate cadence is audible in Resample.
                page.locator("#sampleRecKey").click()
                fixed=page.get_by_role("group",name="Sample recording length")
                fixed.get_by_role("button",name="Fixed recording length").click()
                fixed.get_by_role("button",name="8 steps",exact=True).click()
                page.evaluate("rateProbe.tone()")
                page.locator("#recordOrgan").click()
                expect(page.get_by_role("button",name="Slot 9: Resample 9")).to_be_visible(timeout=5000)
                page.evaluate("rateProbe.stop()")
                with page.expect_download() as dl:
                    page.get_by_role("button",name="Download WAV").click()
                with wave.open(str(dl.value.path()),"rb") as wav:
                    pcm=[v[0]/32768 for v in struct.iter_unpack("<h",wav.readframes(wav.getnframes()))]
                windows=[math.sqrt(sum(v*v for v in pcm[i:i+240])/240)
                         for i in range(1920,len(pcm)-1920,240)]
                loud=sorted(windows)[int(len(windows)*.8)]
                falls=[i for i in range(1,len(windows))
                       if windows[i]<loud*.08 and windows[i-1]>=loud*.08]
                self.assertGreater(loud,.01)
                self.assertGreaterEqual(sum(abs((b-a)*.005-1/12)<.016 for a,b in zip(falls,falls[1:])),7)
                shortcut.click()
                repeat.click()
                repeat_rate=page.get_by_label("Beat Repeat Rate",exact=True)
                expect(repeat_rate).to_have_value("2")
                repeat_rate.press("Home")
                self.assertEqual(page.evaluate("rateProbe.divisions()"),[6,1])
                down.click()
                expect(triplets).to_have_value("1")
                down.click()
                expect(page.get_by_label("Track 2 level",exact=True)).to_have_value("100")
                down.click()
                expect(page.get_by_label("Track 2 pan",exact=True)).to_have_value("0")
                up.click()
                expect(page.get_by_label("Track 2 level",exact=True)).to_have_value("100")
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"]["pads"],[19,27])
                # Reopening restores the original pack variants, not edits.
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 2")
                shortcut.click()
                expect(repeat_rate).to_have_value("2")
                down.click()
                expect(triplets).to_have_value("0")
                expect(rate).to_have_value("2")
                # Unlatched momentary edit is reset on release.
                latch.click()
                gater.hover()
                page.mouse.down()
                expect(rate).to_have_value("2")
                rate.press("Home")
                expect(rate).to_have_value("0")
                page.mouse.up()
                expect(gater).to_have_attribute("aria-pressed","false")
                gater.hover()
                page.mouse.down()
                expect(rate).to_have_value("2")
                page.mouse.up()
