"""Vinyl Wobble/Crackle/Hiss/Filter macros affect actual exported audio."""
import math
import os
from pathlib import Path
import struct
import tempfile
import unittest
import wave

from test_rhythm_grid_fx_pack_audio import setup_card
from test_rhythm_grid_repeat_reverse_audio import frequency_amplitude
from test_song_simulator import call, running


def crossing_range(pcm):
    cross=[i-1-pcm[i-1]/(pcm[i]-pcm[i-1]) for i in range(4800,len(pcm)-4800)
           if pcm[i]>=0 and pcm[i-1]<0]
    intervals=[b-a for a,b in zip(cross,cross[1:])]
    return max(intervals)-min(intervals)


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST")=="1","opt-in Chromium Rhythm test")
class VinylControls(unittest.TestCase):
    def test_vinyl_macros_print_noise_wobble_and_bandwidth_separately(self):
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
                        window.vinylControls={
                          async tone(hz){
                            await enable();this.osc=[];
                            for(const f of hz){
                              const osc=rig.ctx.createOscillator(),gain=rig.ctx.createGain();
                              osc.frequency.value=f;gain.gain.value=.2;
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
                light=fx.get_by_role("button",name="Pad 31 · Light Vinyl")
                heavy=fx.get_by_role("button",name="Pad 32 · Heavy Vinyl")
                controls=[page.get_by_label("Vinyl "+name,exact=True) for name in ("Wobble","Crackle","Hiss","Filter")]
                latch.click()
                light.click()
                for control,value in zip(controls,[25,25,20,30]):
                    expect(control).to_have_value(str(value))

                def capture(slot,values,hz,silent=False):
                    shortcut.click()
                    for control,value in zip(controls,values):
                        control.fill(str(value))
                        expect(control).to_have_value(str(value))
                    page.locator("#sampleRecKey").click()
                    page.get_by_role("button",name=f"Slot {slot}: Empty").click()
                    fixed=page.get_by_role("group",name="Sample recording length")
                    if fixed.get_by_role("button",name="Fixed recording length").get_attribute("aria-pressed")=="false":
                        fixed.get_by_role("button",name="Fixed recording length").click()
                    fixed.get_by_role("button",name="8 steps",exact=True).click()
                    page.evaluate("(hz)=>vinylControls.tone(hz)",hz)
                    page.locator("#recordOrgan").click()
                    if silent:
                        expect(page.locator("#status")).to_contain_text("No audio captured",timeout=5000)
                        expect(page.get_by_role("button",name=f"Slot {slot}: Empty")).to_be_visible()
                        page.evaluate("vinylControls.stop()")
                        return None
                    expect(page.get_by_role("button",name=f"Slot {slot}: Resample {slot}")).to_be_visible(timeout=5000)
                    page.evaluate("vinylControls.stop()")
                    with page.expect_download() as dl:
                        page.get_by_role("button",name="Download WAV").click()
                    with wave.open(str(dl.value.path()),"rb") as wav:
                        return [v[0]/32768 for v in struct.iter_unpack("<h",wav.readframes(wav.getnframes()))]

                capture(9,[0,0,0,0],[],silent=True)
                hiss=capture(10,[0,0,100,0],[])
                crackle=capture(11,[0,100,0,0],[])
                self.assertGreater(math.sqrt(sum(v*v for v in hiss)/len(hiss)),.0005)
                self.assertGreater(max(abs(v) for v in crackle),max(abs(v) for v in hiss)*3)
                self.assertGreater(sum(abs(v)<.0001 for v in crackle),len(crackle)*.8)
                open_tone=capture(12,[0,0,0,0],[60,6000])
                narrow=capture(13,[0,0,0,100],[60,6000])
                for hz in (60,6000):
                    self.assertLess(frequency_amplitude(narrow,hz),frequency_amplitude(open_tone,hz)*.6)
                straight=capture(14,[0,0,0,0],[750])
                wobble=capture(15,[100,0,0,0],[750])
                self.assertGreater(crossing_range(wobble),crossing_range(straight)+.7)
                shortcut.click()
                heavy.click()
                for control,value in zip(controls,[80,100,90,70]):
                    expect(control).to_have_value(str(value))
                controls[1].fill("0")
                controls[2].fill("0")
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"]["pads"],[32])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 2")
                shortcut.click()
                for control,value in zip(controls,[80,100,90,70]):
                    expect(control).to_have_value(str(value))
                light.click()
                for control,value in zip(controls,[25,25,20,30]):
                    expect(control).to_have_value(str(value))
