"""Edit pad keeps a session pack draft, not project or real card edits."""
import json
import math
import os
from pathlib import Path
import struct
import tempfile
import unittest
import wave

from test_rhythm_grid_fx_pack_audio import setup_card, write_map
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST")=="1","opt-in Chromium Rhythm test")
class GridEditDraft(unittest.TestCase):
    def test_pack_scoped_edit_recall_after_release_and_project_switch(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            slots=["gater:4","gater:2","repeat:4"]+[None]*13
            write_map(card,slots)
            write_map(card,slots,pack="01_Default")
            pack_path=Path(card)/"00_Buddy"/"sim-grid-fx.json"
            original=pack_path.read_bytes()
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()
                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        window.packDraftProbe={
                          key:()=>gridDraftKey(),
                          async tone(){
                            await enable();const osc=rig.ctx.createOscillator(),gain=rig.ctx.createGain();
                            osc.frequency.value=750;gain.gain.value=.3;
                            osc.connect(gain).connect(rig.input);osc.start();this.osc=osc;
                          },
                          stop(){this.osc?.stop();}
                        };
                    """)
                page.route("**/lab.js",instrument)
                start=url+"/?card=sim&pattern=buddy-backbeat"
                page.goto(start)
                expect(page.locator("#status")).to_contain_text("revision 1")
                shortcut=page.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True)
                shortcut.click()
                fx=page.locator("#fxpad")
                edit=fx.get_by_role("button",name="Pad 15 · Edit")
                latch=fx.get_by_role("button",name="Pad 16 · Latch")
                first=fx.locator('[data-pad="17"]')
                second=fx.locator('[data-pad="18"]')
                repeat=fx.locator('[data-pad="19"]')
                rate=page.get_by_label("Gater Rate",exact=True)
                wet=page.get_by_label("Beat Repeat Wet/Dry",exact=True)
                edit.click()
                expect(edit).to_have_attribute("aria-pressed","true")
                first.hover()
                page.mouse.down()
                rate.press("End")
                page.mouse.up()
                expect(first).to_have_attribute("aria-label","Pad 17 · 1/32 Gater · Draft")
                second.hover()
                page.mouse.down()
                expect(rate).to_have_value("1")
                page.mouse.up()
                first.hover()
                page.mouse.down()
                expect(rate).to_have_value("3")
                page.mouse.up()
                repeat.hover()
                page.mouse.down()
                wet.fill("45")
                page.mouse.up()
                expect(repeat).to_have_attribute("data-pack-edited","true")
                edit.click()
                expect(edit).to_have_attribute("aria-pressed","false")
                first.hover()
                page.mouse.down()
                rate.press("Home")
                expect(rate).to_have_value("0")
                page.mouse.up()
                first.hover()
                page.mouse.down()
                expect(rate).to_have_value("3")
                page.mouse.up()
                # The draft actually gates the master mix at 62.5ms.
                latch.click()
                first.click()
                expect(rate).to_have_value("3")
                page.locator("#sampleRecKey").click()
                fixed=page.get_by_role("group",name="Sample recording length")
                fixed.get_by_role("button",name="Fixed recording length").click()
                fixed.get_by_role("button",name="8 steps",exact=True).click()
                page.evaluate("packDraftProbe.tone()")
                page.locator("#recordOrgan").click()
                expect(page.get_by_role("button",name="Slot 9: Resample 9")).to_be_visible(timeout=5000)
                page.evaluate("packDraftProbe.stop()")
                with page.expect_download() as dl:
                    page.get_by_role("button",name="Download WAV").click()
                with wave.open(str(dl.value.path()),"rb") as wav:
                    pcm=[v[0]/32768 for v in struct.iter_unpack("<h",wav.readframes(wav.getnframes()))]
                windows=[math.sqrt(sum(v*v for v in pcm[i:i+120])/120)
                         for i in range(1920,len(pcm)-1920,120)]
                loud=sorted(windows)[int(len(windows)*.8)]
                falls=[i for i in range(1,len(windows)) if windows[i]<loud*.08 and windows[i-1]>=loud*.08]
                self.assertGreaterEqual(sum(abs((b-a)*.0025-.0625)<.009 for a,b in zip(falls,falls[1:])),10)
                shortcut.click()
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                saved=call(url)
                self.assertEqual(saved["pattern"]["stockGridFxLatch"]["pads"],[17])
                self.assertNotIn("stockGridFxParams",saved["pattern"])
                self.assertEqual(pack_path.read_bytes(),original)
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 2")
                shortcut.click()
                expect(rate).to_have_value("3")
                expect(edit).to_have_attribute("aria-pressed","false")
                # Same map, different project still has the PACK draft.
                page.goto(start+"&pack=00_Buddy&project=Other")
                expect(page.locator("#status")).to_contain_text("revision 1")
                shortcut.click()
                first.hover()
                page.mouse.down()
                expect(rate).to_have_value("3")
                page.mouse.up()
                repeat.hover()
                page.mouse.down()
                expect(wet).to_have_value("45")
                page.mouse.up()
                # Another pack with identical pad layout cannot inherit it.
                page.goto(start+"&pack=01_Default&project=Default")
                expect(page.locator("#status")).to_contain_text("revision 1")
                shortcut.click()
                first.hover()
                page.mouse.down()
                expect(rate).to_have_value("2")
                page.mouse.up()
                page.goto(start)
                expect(page.locator("#status")).to_contain_text("revision 2")
                shortcut.click()
                expect(rate).to_have_value("3")
                # Changed layout in the SAME pack cannot reinterpret draft
                # edits or its previous latch.
                remapped=slots[:]
                remapped[0],remapped[1]=remapped[1],remapped[0]
                write_map(card,remapped)
                page.reload()
                expect(page.locator("#status")).to_contain_text("Grid FX mapping changed")
                shortcut.click()
                first.hover()
                page.mouse.down()
                expect(rate).to_have_value("1")
                page.mouse.up()
                write_map(card,slots)
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 2")
                shortcut.click()
                expect(rate).to_have_value("3")
                # Corrupted or incompatible persisted draft refuses all edits.
                key=page.evaluate("packDraftProbe.key()")
                draft=json.loads(page.evaluate("(key)=>sessionStorage.getItem(key)",key))
                draft["pads"]["18"]={"division":77}
                page.evaluate("([key,draft])=>sessionStorage.setItem(key,JSON.stringify(draft))",[key,draft])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 2")
                shortcut.click()
                expect(rate).to_have_value("2")
                expect(page.locator("#viewInfo")).to_contain_text("Session draft storage unavailable or invalid")
                self.assertEqual(pack_path.read_bytes(),original)
