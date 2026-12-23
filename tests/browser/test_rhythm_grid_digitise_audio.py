"""Custom Digitise pads: real held/quantized PCM, family latch and reload."""
import os
from collections import Counter
import struct
import tempfile
import unittest
import wave

from test_rhythm_grid_fx_pack_audio import setup_card, write_map
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class Digitise(unittest.TestCase):
    def test_custom_digitise_pads_sound_and_share_family(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            slots=["digitise:1","digitise:1","gater:4"]+[None]*13
            write_map(card,slots)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()
                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        window.digitProbe={
                          active:()=>[!!rig.performanceDigitise,!!rig.performanceGater],
                          async tone(){
                            await enable();const osc=rig.ctx.createOscillator(),gain=rig.ctx.createGain();
                            osc.frequency.value=750;gain.gain.value=.3;
                            osc.connect(gain).connect(rig.input);osc.start();this.osc=osc;
                          },
                          stop(){this.osc?.stop();}
                        };
                    """)
                page.route("**/lab.js",instrument)
                a=url+"/?card=sim&pattern=buddy-backbeat"
                page.goto(a)
                expect(page.locator("#status")).to_contain_text("revision 1")
                shortcut=page.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True)
                shortcut.click()
                fx=page.locator("#fxpad")
                first=fx.get_by_role("button",name="Pad 17 · Lo-fi Digitise")
                second=fx.get_by_role("button",name="Pad 18 · Lo-fi Digitise")
                gate=fx.get_by_role("button",name="Pad 19 · 1/16 Gater")
                latch=fx.get_by_role("button",name="Pad 16 · Latch")
                first.hover()
                page.mouse.down()
                self.assertEqual(page.evaluate("digitProbe.active()"),[True,False])
                page.mouse.up()
                self.assertEqual(page.evaluate("digitProbe.active()"),[False,False])

                def capture(slot):
                    page.locator("#sampleRecKey").click()
                    pad=page.get_by_role("button",name=f"Slot {slot}: Empty")
                    pad.click()
                    fixed=page.get_by_role("group",name="Sample recording length")
                    if fixed.get_by_role("button",name="Fixed recording length").get_attribute("aria-pressed")=="false":
                        fixed.get_by_role("button",name="Fixed recording length").click()
                    fixed.get_by_role("button",name="8 steps",exact=True).click()
                    page.evaluate("digitProbe.tone()")
                    page.locator("#recordOrgan").click()
                    expect(page.get_by_role("button",name=f"Slot {slot}: Resample {slot}")).to_be_visible(timeout=5000)
                    page.evaluate("digitProbe.stop()")
                    with page.expect_download() as dl:
                        page.get_by_role("button",name="Download WAV").click()
                    with wave.open(str(dl.value.path()),"rb") as wav:
                        self.assertEqual((wav.getframerate(),wav.getnframes()),(48000,48000))
                        return [v[0] for v in struct.iter_unpack("<h",wav.readframes(48000))][2400:-2400]

                dry=capture(9)
                shortcut.click()
                latch.click()
                first.click()
                second.click()
                expect(first).to_have_attribute("aria-pressed","false")
                expect(second).to_have_attribute("aria-pressed","true")
                gate.click()
                self.assertEqual(page.evaluate("digitProbe.active()"),[True,True])
                gate.click()
                self.assertEqual(page.evaluate("digitProbe.active()"),[True,False])
                crushed=capture(10)
                def repeated(data):
                    return sum(x==y for x,y in zip(data,data[1:]))/(len(data)-1)
                self.assertGreater(max(abs(v) for v in crushed),200)
                def concentrated(data):
                    return sum(n for _,n in Counter(data).most_common(16))/len(data)
                self.assertGreater(repeated(crushed),.65, (repeated(dry),repeated(crushed)))
                self.assertGreater(repeated(crushed),repeated(dry)+.5)
                self.assertGreater(concentrated(crushed),concentrated(dry)+.5, (concentrated(dry),concentrated(crushed)))
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"]["pads"],[18])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 2")
                shortcut.click()
                expect(second).to_have_attribute("aria-pressed","true")
                page.goto(a+"&pack=00_Buddy&project=Other")
                expect(page.locator("#status")).to_contain_text("revision 1")
                shortcut.click()
                expect(second).to_have_attribute("aria-pressed","false")
                self.assertEqual(page.evaluate("digitProbe.active()"),[False,False])
