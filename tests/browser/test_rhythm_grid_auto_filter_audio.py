"""Custom Auto Filter pads: swept low-pass PCM, family latch and reload."""
import os
import math
import struct
import tempfile
import unittest
import wave

from test_rhythm_grid_fx_pack_audio import layout_key, setup_card, write_map
from test_song_simulator import call, running


class AutoFilterCard(unittest.TestCase):
    def test_all_seven_independent_families_save_and_reload(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            pattern=setup_card(card,url)
            slots=["repeat:1","reverser:1","gater:4","phaser:1","vinyl:2","digitise:1","autofilter:1"]+[None]*9
            write_map(card,slots)
            snapshot=call(url)
            latch={"version":2,"enabled":True,"pads":list(range(17,24)),"layout":layout_key(slots)}
            result=call(url,dict(revision=snapshot["revision"],pattern=dict(pattern,stockGridFxLatch=latch)))
            saved=call(url)
            self.assertEqual(saved["revision"],result["revision"])
            self.assertEqual(saved["pattern"]["stockGridFxLatch"],latch)


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class AutoFilter(unittest.TestCase):
    def test_custom_auto_filter_pads_sound_and_share_family(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            slots=["autofilter:1","autofilter:1","gater:4"]+[None]*13
            write_map(card,slots)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()
                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        window.filterProbe={
                          active:()=>[!!rig.performanceAutoFilter,!!rig.performanceGater],
                          async tone(){
                            await enable();const osc=rig.ctx.createOscillator(),gain=rig.ctx.createGain();
                            osc.frequency.value=4000;gain.gain.value=.3;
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
                first=fx.get_by_role("button",name="Pad 17 · Low-pass Auto Filter")
                second=fx.get_by_role("button",name="Pad 18 · Low-pass Auto Filter")
                gate=fx.get_by_role("button",name="Pad 19 · 1/16 Gater")
                latch=fx.get_by_role("button",name="Pad 16 · Latch")
                first.hover()
                page.mouse.down()
                self.assertEqual(page.evaluate("filterProbe.active()"),[True,False])
                page.mouse.up()
                self.assertEqual(page.evaluate("filterProbe.active()"),[False,False])

                def capture(slot):
                    page.locator("#sampleRecKey").click()
                    pad=page.get_by_role("button",name=f"Slot {slot}: Empty")
                    pad.click()
                    fixed=page.get_by_role("group",name="Sample recording length")
                    if fixed.get_by_role("button",name="Fixed recording length").get_attribute("aria-pressed")=="false":
                        fixed.get_by_role("button",name="Fixed recording length").click()
                    fixed.get_by_role("button",name="16 steps",exact=True).click()
                    page.evaluate("filterProbe.tone()")
                    page.locator("#recordOrgan").click()
                    expect(page.get_by_role("button",name=f"Slot {slot}: Resample {slot}")).to_be_visible(timeout=5000)
                    page.evaluate("filterProbe.stop()")
                    with page.expect_download() as dl:
                        page.get_by_role("button",name="Download WAV").click()
                    with wave.open(str(dl.value.path()),"rb") as wav:
                        self.assertEqual((wav.getframerate(),wav.getnframes()),(48000,96000))
                        return [v[0] for v in struct.iter_unpack("<h",wav.readframes(96000))][2400:-2400]

                dry=capture(9)
                shortcut.click()
                latch.click()
                first.click()
                second.click()
                expect(first).to_have_attribute("aria-pressed","false")
                expect(second).to_have_attribute("aria-pressed","true")
                gate.click()
                self.assertEqual(page.evaluate("filterProbe.active()"),[True,True])
                gate.click()
                self.assertEqual(page.evaluate("filterProbe.active()"),[True,False])
                filtered=capture(10)
                def rms(data, start, end):
                    segment=data[start:end]
                    return math.sqrt(sum(v*v for v in segment)/len(segment))
                # One full 120 BPM bar; the LFO is already running before
                # recording begins, so compare phase-independent windows.
                levels=[rms(filtered,i,i+2400) for i in range(0,len(filtered)-2400,2400)]
                dry_level=rms(dry,6000,8400)
                low,high=min(levels),max(levels)
                self.assertGreater(high,low*3, (low,high,dry_level))
                self.assertLess(high,dry_level*.8, (low,high,dry_level))
                self.assertGreater(high,dry_level*.15)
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
                self.assertEqual(page.evaluate("filterProbe.active()"),[False,False])
