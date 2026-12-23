"""Macro 5 Repeat blend and Macro 1 Reverser rate on the real stock panel."""
import math
import os
from pathlib import Path
import struct
import tempfile
import unittest
import wave

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


def frequency_amplitude(pcm, hz, rate=48000):
    # Use a 0.5-second steady segment, so 640 and 1280 cycles are exact.
    data=pcm[12000:36000]
    omega=2*math.pi*hz/rate
    real=sum(x*math.cos(i*omega) for i,x in enumerate(data))
    imag=sum(x*math.sin(i*omega) for i,x in enumerate(data))
    return 2*math.hypot(real,imag)/len(data)


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST")=="1","opt-in Chromium Rhythm test")
class RepeatReverseControls(unittest.TestCase):
    def test_repeat_mix_blends_captured_and_live_tone_and_reverse_edits_are_temporary(self):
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
                        window.blendProbe={
                          async tone(){
                            await enable();const osc=rig.ctx.createOscillator(),gain=rig.ctx.createGain();
                            osc.frequency.value=640;gain.gain.value=.3;
                            osc.connect(gain).connect(rig.input);osc.start();this.osc=osc;
                          },
                          live(){this.osc.frequency.value=1280;},
                          stop(){this.osc?.stop();},
                          reverse:()=>rig.reverserDivision
                        };
                    """)
                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 1")
                shortcut=page.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True)
                shortcut.click()
                fx=page.locator("#fxpad")
                latch=fx.get_by_role("button",name="Pad 16 · Latch")
                repeat=fx.get_by_role("button",name="Pad 19 · 1/16 Beat Repeat")
                another=fx.get_by_role("button",name="Pad 18 · 1/8 Beat Repeat")
                reverse=fx.get_by_role("button",name="Pad 24 · 1/16 Reverser")
                mix=page.get_by_label("Beat Repeat Wet/Dry",exact=True)
                rate=page.get_by_label("Reverser Rate",exact=True)
                latch.click()
                page.evaluate("blendProbe.tone()")
                page.wait_for_timeout(300)
                repeat.click()
                expect(mix).to_have_value("100")
                page.wait_for_timeout(170)
                page.evaluate("blendProbe.live()")

                def capture(slot,value):
                    shortcut.click()
                    mix.fill(str(value))
                    expect(mix).to_have_value(str(value))
                    page.locator("#sampleRecKey").click()
                    page.get_by_role("button",name=f"Slot {slot}: Empty").click()
                    fixed=page.get_by_role("group",name="Sample recording length")
                    if fixed.get_by_role("button",name="Fixed recording length").get_attribute("aria-pressed")=="false":
                        fixed.get_by_role("button",name="Fixed recording length").click()
                    fixed.get_by_role("button",name="8 steps",exact=True).click()
                    page.locator("#recordOrgan").click()
                    expect(page.get_by_role("button",name=f"Slot {slot}: Resample {slot}")).to_be_visible(timeout=5000)
                    with page.expect_download() as dl:
                        page.get_by_role("button",name="Download WAV").click()
                    with wave.open(str(dl.value.path()),"rb") as wav:
                        pcm=[v[0]/32768 for v in struct.iter_unpack("<h",wav.readframes(wav.getnframes()))]
                    return [frequency_amplitude(pcm,hz) for hz in (640,1280)]

                # The first call starts in Grid FX; Sample Rec captures without
                # cancelling the latch. Wet/dry edits must not recapture live.
                wet=capture(9,100)
                half=capture(10,50)
                dry=capture(11,0)
                page.evaluate("blendProbe.stop()")
                self.assertGreater(wet[0],.01)
                self.assertGreater(dry[1],.01)
                self.assertLess(wet[1],wet[0]*.08)
                self.assertLess(dry[0],dry[1]*.08)
                self.assertAlmostEqual(half[0]/wet[0],.5,delta=.09)
                self.assertAlmostEqual(half[1]/dry[1],.5,delta=.09)
                shortcut.click()
                expect(mix).to_have_value("0")
                another.click()
                expect(mix).to_have_value("100")
                reverse.click()
                expect(rate).to_have_value("2")
                rate.press("End")
                expect(rate).to_have_value("3")
                self.assertEqual(page.evaluate("blendProbe.reverse()"),8)
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"]["pads"],[18,24])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 2")
                shortcut.click()
                expect(mix).to_have_value("100")
                page.locator("#first").click()
                expect(rate).to_have_value("2")
                self.assertEqual(page.evaluate("blendProbe.reverse()"),4)
