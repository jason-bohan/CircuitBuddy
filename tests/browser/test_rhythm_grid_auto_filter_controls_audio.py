"""Temporary Auto Filter macro pages and low/band/high-pass rendered audio."""
import os
import struct
import tempfile
import unittest
import wave

from test_rhythm_grid_fx_pack_audio import setup_card, write_map
from test_rhythm_grid_repeat_reverse_audio import frequency_amplitude
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST")=="1","opt-in Chromium Rhythm test")
class AutoFilterControls(unittest.TestCase):
    def test_filter_modes_resonance_and_temporary_macro_recall(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            write_map(card,["autofilter:1","autofilter:1"]+[None]*14)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()

                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        window.autoControls={
                          async tone(){
                            await enable();this.osc=[];
                            for(const hz of [100,2000,6000]){
                              const osc=rig.ctx.createOscillator(),gain=rig.ctx.createGain();
                              osc.frequency.value=hz;gain.gain.value=.1;
                              osc.connect(gain).connect(rig.input);osc.start();this.osc.push(osc);
                            }
                          },
                          stop(){for(const osc of this.osc)osc.stop();}
                        };
                    """)
                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 1")
                shortcut=page.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True)
                shortcut.click()
                fx=page.locator("#fxpad")
                latch=fx.get_by_role("button",name="Pad 16 · Latch")
                first=fx.get_by_role("button",name="Pad 17 · Low-pass Auto Filter")
                second=fx.get_by_role("button",name="Pad 18 · Low-pass Auto Filter")
                rate=page.get_by_label("Auto Filter Rate",exact=True)
                shape=page.get_by_label("Auto Filter LFO Shape",exact=True)
                depth=page.get_by_label("Auto Filter Depth",exact=True)
                mode=page.get_by_label("Auto Filter Filter Type",exact=True)
                freq=page.get_by_label("Auto Filter Frequency",exact=True)
                resonance=page.get_by_label("Auto Filter Resonance",exact=True)
                latch.click()
                first.click()
                expect(rate).to_have_attribute("aria-valuetext","1 bar")
                expect(shape).to_have_attribute("aria-valuetext","Triangle")
                expect(depth).to_have_value("40")
                expect(mode).to_have_attribute("aria-valuetext","Low-pass")
                expect(freq).to_have_value("80")
                expect(resonance).to_have_value("63")
                rate.fill("3")
                shape.fill("1")
                expect(rate).to_have_attribute("aria-valuetext","1/2 bar")
                expect(shape).to_have_attribute("aria-valuetext","Square")
                depth.fill("0")

                def capture(slot,filter_type,res):
                    shortcut.click()
                    mode.fill(str(filter_type))
                    resonance.fill(str(res))
                    expect(mode).to_have_value(str(filter_type))
                    expect(resonance).to_have_value(str(res))
                    page.locator("#sampleRecKey").click()
                    page.get_by_role("button",name=f"Slot {slot}: Empty").click()
                    fixed=page.get_by_role("group",name="Sample recording length")
                    if fixed.get_by_role("button",name="Fixed recording length").get_attribute("aria-pressed")=="false":
                        fixed.get_by_role("button",name="Fixed recording length").click()
                    fixed.get_by_role("button",name="8 steps",exact=True).click()
                    page.evaluate("autoControls.tone()")
                    page.locator("#recordOrgan").click()
                    expect(page.get_by_role("button",name=f"Slot {slot}: Resample {slot}")).to_be_visible(timeout=5000)
                    page.evaluate("autoControls.stop()")
                    with page.expect_download() as dl:
                        page.get_by_role("button",name="Download WAV").click()
                    with wave.open(str(dl.value.path()),"rb") as wav:
                        pcm=[v[0]/32768 for v in struct.iter_unpack("<h",wav.readframes(wav.getnframes()))]
                    return [frequency_amplitude(pcm,hz) for hz in (100,2000,6000)]

                low=capture(9,0,63)
                band=capture(10,1,63)
                high=capture(11,2,63)
                resonant=capture(12,1,100)
                self.assertGreater(low[0],.005)
                self.assertGreater(high[2],.005)
                self.assertGreater(low[0],high[0]*8)
                self.assertGreater(high[2],low[2]*5)
                self.assertGreater(band[1],band[0]*5)
                self.assertGreater(resonant[1],band[1]*3)
                shortcut.click()
                freq.fill("30")
                expect(freq).to_have_value("30")
                second.click()
                expect(rate).to_have_value("4")
                expect(shape).to_have_value("0")
                expect(depth).to_have_value("40")
                expect(mode).to_have_value("0")
                expect(freq).to_have_value("80")
                expect(resonance).to_have_value("63")
                mode.fill("2")
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"]["pads"],[18])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 2")
                shortcut.click()
                expect(mode).to_have_value("0")
                expect(freq).to_have_value("80")
                latch.click()
                first.hover()
                page.mouse.down()
                depth.fill("0")
                mode.fill("2")
                page.mouse.up()
                first.hover()
                page.mouse.down()
                expect(depth).to_have_value("40")
                expect(mode).to_have_value("0")
                page.mouse.up()
