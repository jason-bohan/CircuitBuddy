"""Temporary Phaser rate, depth, feedback and centre on actual PCM."""
import math
import os
from pathlib import Path
import struct
import tempfile
import unittest
import wave

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST")=="1","opt-in Chromium Rhythm test")
class PhaserControls(unittest.TestCase):
    def test_phaser_depth_and_rate_sound_and_variant_defaults_remain_separate(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            (Path(card)/"00_Buddy"/"sim-grid-fx.json").unlink()
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()

                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        window.phaserControls={
                          async tone(hz){
                            await enable();const osc=rig.ctx.createOscillator(),gain=rig.ctx.createGain();
                            osc.frequency.value=hz;gain.gain.value=.4;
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
                light=fx.get_by_role("button",name="Pad 29 · Light Phaser")
                heavy=fx.get_by_role("button",name="Pad 30 · Heavy Phaser")
                rate=page.get_by_label("Phaser Rate",exact=True)
                depth=page.get_by_label("Phaser Depth",exact=True)
                feedback=page.get_by_label("Phaser Feedback",exact=True)
                centre=page.get_by_label("Phaser Centre",exact=True)
                latch.click()
                light.click()
                expect(rate).to_have_value("3")
                expect(depth).to_have_value("45")
                expect(feedback).to_have_value("0")
                expect(centre).to_have_value("60")

                def capture(slot,rate_value,depth_value,feedback_value,centre_value,hz=1700):
                    shortcut.click()
                    for control,value in [(rate,rate_value),(depth,depth_value),(feedback,feedback_value),(centre,centre_value)]:
                        control.fill(str(value))
                        expect(control).to_have_value(str(value))
                    page.locator("#sampleRecKey").click()
                    page.get_by_role("button",name=f"Slot {slot}: Empty").click()
                    fixed=page.get_by_role("group",name="Sample recording length")
                    if fixed.get_by_role("button",name="Fixed recording length").get_attribute("aria-pressed")=="false":
                        fixed.get_by_role("button",name="Fixed recording length").click()
                    fixed.get_by_role("button",name="8 steps",exact=True).click()
                    page.evaluate("(hz)=>phaserControls.tone(hz)",hz)
                    page.locator("#recordOrgan").click()
                    expect(page.get_by_role("button",name=f"Slot {slot}: Resample {slot}")).to_be_visible(timeout=5000)
                    page.evaluate("phaserControls.stop()")
                    with page.expect_download() as dl:
                        page.get_by_role("button",name="Download WAV").click()
                    with wave.open(str(dl.value.path()),"rb") as wav:
                        pcm=[v[0]/32768 for v in struct.iter_unpack("<h",wav.readframes(wav.getnframes()))]
                    return [math.sqrt(sum(v*v for v in pcm[i:i+2400])/2400)
                            for i in range(4800,len(pcm)-4800,2400)]

                static=capture(9,3,0,0,60)
                swept=capture(10,2,75,0,60)
                shifted=capture(11,3,0,0,20)
                reference=capture(12,3,0,0,60,2200)
                resonant=capture(13,3,0,100,60,2200)
                self.assertGreater(max(static),.005)
                self.assertGreater(max(swept)-min(swept),max(static)*.15)
                self.assertLess(max(static)-min(static),max(static)*.03)
                def average(values):
                    return sum(values)/len(values)
                self.assertGreater(abs(average(shifted)-average(static)),average(static)*.1)
                self.assertGreater(abs(average(resonant)-average(reference)),average(reference)*.1)
                shortcut.click()
                heavy.click()
                expect(depth).to_have_value("80")
                expect(feedback).to_have_value("20")
                expect(centre).to_have_value("60")
                depth.fill("10")
                feedback.fill("100")
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"]["pads"],[30])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 2")
                shortcut.click()
                expect(depth).to_have_value("80")
                expect(feedback).to_have_value("20")
                light.click()
                expect(depth).to_have_value("45")
                expect(feedback).to_have_value("0")
