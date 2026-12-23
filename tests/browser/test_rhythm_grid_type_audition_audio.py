"""Macro 2 temporary effect type audits, actual audio and latch safety."""
import os
from pathlib import Path
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST")=="1","opt-in Chromium Rhythm test")
class GridTypeAudition(unittest.TestCase):
    def test_type_audition_keeps_original_latch_and_releases_wet_signal(self):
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
                        window.typeProbe={
                          active:()=>gridFamilies.map(f=>[f.activePad,f.latchedPad]),
                          async tone(){
                            await enable();
                            const osc=rig.ctx.createOscillator(),gain=rig.ctx.createGain(),meter=rig.ctx.createAnalyser();
                            osc.frequency.value=750;gain.gain.value=.3;meter.fftSize=256;
                            osc.connect(gain).connect(rig.input);rig.gridFX.connect(meter);
                            osc.start();this.osc=osc;this.meter=meter;
                          },
                          async signal(){
                            const data=new Float32Array(this.meter.fftSize),values=[];
                            for(let i=0;i<45;i++){this.meter.getFloatTimeDomainData(data);
                              values.push(Math.max(...data.map(Math.abs)));await new Promise(r=>setTimeout(r,10));}
                            return values;
                          },
                          stop(){this.osc?.stop();rig.gridFX.disconnect(this.meter);}
                        };
                    """)
                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 1")
                page.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True).click()
                fx=page.locator("#fxpad")
                latch=fx.get_by_role("button",name="Pad 16 · Latch")
                repeat=fx.locator('[data-pad="19"]')
                reverse=fx.locator('[data-pad="23"]')
                gater=fx.locator('[data-pad="27"]')
                type_dial=page.get_by_label("Grid FX Type",exact=True)
                latch.click()
                repeat.click()
                gater.click()
                page.locator("#second").click()
                expect(type_dial).to_have_attribute("aria-valuetext","Beat Repeat")
                # Gater is already latched and excluded from the Type choices.
                expect(type_dial).to_have_attribute("max","5")
                type_dial.fill("1")
                expect(type_dial).to_have_attribute("aria-valuetext","Reverser")
                expect(repeat).to_have_attribute("aria-label","Pad 19 · 1/4 Reverser · Audition")
                states=page.evaluate("typeProbe.active()")
                self.assertEqual(states[0],[19,19])
                self.assertEqual(states[1],[19,None])
                self.assertEqual(states[2],[27,27])
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"]["pads"],[19,27])
                self.assertNotIn("stockGridFxSlots",call(url))
                latch.click()
                self.assertEqual(page.evaluate("typeProbe.active()"),[[None,None]]*7)
                expect(repeat).to_have_attribute("aria-label","Pad 19 · 1/16 Beat Repeat")
                # A momentary Reverser changed into default Gater actually
                # changes the audio path, not only the family label.
                reverse.hover()
                page.mouse.down()
                expect(type_dial).to_have_attribute("aria-valuetext","Reverser")
                type_dial.fill("2")
                expect(type_dial).to_have_attribute("aria-valuetext","Gater")
                expect(reverse).to_have_attribute("aria-label","Pad 23 · 1/16 Gater · Audition")
                self.assertEqual(page.evaluate("typeProbe.active()")[1:3],[[None,None],[23,None]])
                page.evaluate("typeProbe.tone()")
                values=page.evaluate("typeProbe.signal()")
                self.assertGreater(max(values),.03)
                self.assertGreater(sum(x<max(values)*.05 for x in values),5)
                page.mouse.up()
                expect(reverse).to_have_attribute("aria-label","Pad 23 · 1/4 Reverser")
                self.assertEqual(page.evaluate("typeProbe.active()"),[[None,None]]*7)
                dry=page.evaluate("typeProbe.signal()")
                self.assertGreater(min(dry),max(dry)*.8)
                page.evaluate("typeProbe.stop()")
                # Returning to original choice while held restores it.
                reverse.hover()
                page.mouse.down()
                type_dial.fill("2")
                type_dial.fill("1")
                expect(reverse).to_have_attribute("aria-label","Pad 23 · 1/4 Reverser")
                self.assertEqual(page.evaluate("typeProbe.active()")[1],[23,None])
                page.keyboard.press("Escape")
                page.mouse.up()
                self.assertEqual(page.evaluate("typeProbe.active()"),[[None,None]]*7)
                # Pack mapping and project latch remain independent of audition.
                self.assertNotIn("stockGridFxSlots",call(url))
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"]["pads"],[19,27])
