"""Temporary Digitise sample reduction and bitcrush macros through real WAV."""
from collections import Counter
import os
import struct
import tempfile
import unittest
import wave

from test_rhythm_grid_fx_pack_audio import setup_card, write_map
from test_song_simulator import call, running


def repeated(data):
    return sum(x==y for x,y in zip(data,data[1:]))/(len(data)-1)


def concentrated(data):
    return sum(n for _,n in Counter(data).most_common(16))/len(data)


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST")=="1","opt-in Chromium Rhythm test")
class DigitiseControls(unittest.TestCase):
    def test_sample_reduction_and_bitcrush_are_independent_temporary_controls(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            write_map(card,["digitise:1","digitise:1"]+[None]*14)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()

                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        window.digitControls={
                          async tone(){
                            await enable();const osc=rig.ctx.createOscillator(),gain=rig.ctx.createGain();
                            osc.frequency.value=750;gain.gain.value=.7;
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
                first=fx.get_by_role("button",name="Pad 17 · Lo-fi Digitise")
                second=fx.get_by_role("button",name="Pad 18 · Lo-fi Digitise")
                rate=page.get_by_label("Digitise Sample Reduction",exact=True)
                crush=page.get_by_label("Digitise Bitcrush",exact=True)
                latch.click()
                first.click()
                expect(rate).to_have_value("50")
                expect(crush).to_have_value("50")

                def capture(slot,sample_reduction,bitcrush):
                    shortcut.click()
                    rate.fill(str(sample_reduction))
                    crush.fill(str(bitcrush))
                    expect(rate).to_have_value(str(sample_reduction))
                    expect(crush).to_have_value(str(bitcrush))
                    page.locator("#sampleRecKey").click()
                    page.get_by_role("button",name=f"Slot {slot}: Empty").click()
                    fixed=page.get_by_role("group",name="Sample recording length")
                    if fixed.get_by_role("button",name="Fixed recording length").get_attribute("aria-pressed")=="false":
                        fixed.get_by_role("button",name="Fixed recording length").click()
                    fixed.get_by_role("button",name="8 steps",exact=True).click()
                    page.evaluate("digitControls.tone()")
                    page.locator("#recordOrgan").click()
                    expect(page.get_by_role("button",name=f"Slot {slot}: Resample {slot}")).to_be_visible(timeout=5000)
                    page.evaluate("digitControls.stop()")
                    with page.expect_download() as dl:
                        page.get_by_role("button",name="Download WAV").click()
                    with wave.open(str(dl.value.path()),"rb") as wav:
                        pcm=[v[0] for v in struct.iter_unpack("<h",wav.readframes(wav.getnframes()))]
                    return pcm[2400:-2400]

                clean=capture(9,0,0)
                held=capture(10,100,0)
                crushed=capture(11,0,100)
                both=capture(12,50,50)
                self.assertGreater(repeated(held),repeated(clean)+.6)
                self.assertGreater(concentrated(crushed),concentrated(held)+.35)
                self.assertGreater(concentrated(crushed),concentrated(clean)+.5)
                self.assertGreater(repeated(both),repeated(clean)+.5)
                self.assertGreater(max(abs(v) for v in crushed),200)
                shortcut.click()
                rate.fill("100")
                crush.fill("0")
                second.click()
                expect(rate).to_have_value("50")
                expect(crush).to_have_value("50")
                rate.fill("0")
                crush.fill("100")
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"]["pads"],[18])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 2")
                shortcut.click()
                expect(rate).to_have_value("50")
                expect(crush).to_have_value("50")
                latch.click()
                first.hover()
                page.mouse.down()
                rate.fill("0")
                crush.fill("100")
                page.mouse.up()
                first.hover()
                page.mouse.down()
                expect(rate).to_have_value("50")
                expect(crush).to_have_value("50")
                page.mouse.up()
