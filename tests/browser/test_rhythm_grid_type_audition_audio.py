"""Macro 2 temporary effect type audits, actual audio and latch safety."""
import json
import os
import tempfile
import unittest
from pathlib import Path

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
                            const osc=rig.ctx.createOscillator(),gain=rig.ctx.createGain();
                            osc.frequency.value=750;gain.gain.value=.3;
                            osc.connect(gain).connect(rig.input);
                            osc.start();this.osc=osc;this.captureId=0;
                          },
                          async signal(){
                            const id=++this.captureId,port=rig.gridFX.port;
                            return await new Promise((resolve,reject)=>{
                              const reply=({data})=>{
                                if(data.typeProbeId!==id)return;
                                clearTimeout(timeout);port.removeEventListener("message",reply);resolve(data.peaks);
                              };
                              const timeout=setTimeout(()=>{
                                port.removeEventListener("message",reply);reject(new Error("Grid FX capture timed out"));
                              },5000);
                              port.addEventListener("message",reply);port.start();
                              // FIFO with the actual UI command messages, then capture
                              // consecutive rendered blocks instead of wall-clock samples.
                              port.postMessage({typeProbeCapture:id,blockCount:160,warm:id===1});
                            });
                          },
                          stop(){this.osc?.stop();}
                        };
                    """)
                def instrument_audio_module(route):
                    response=route.fetch()
                    # Chromium loads AudioWorklet modules outside the page's usual
                    # request interception. Inject the unmodified processor plus a
                    # capture-only subclass through the module URL, as in the Bass PCM test.
                    original=(Path(__file__).resolve().parents[2]/"web"/"rhythm-fx.js").read_text()
                    marker='registerProcessor("rhythm-grid-fx",RhythmGridFX);'
                    self.assertIn(marker,original)
                    source=original.replace(marker,"""
                        class RhythmGridFXProbe extends RhythmGridFX{
                          constructor(){
                            super();
                            const message=this.port.onmessage;
                            this.port.onmessage=event=>{
                              if(event.data.typeProbeCapture!==undefined){
                                this.capture={id:event.data.typeProbeCapture,
                                  blockCount:event.data.blockCount,warm:event.data.warm,peaks:[]};
                              }else message(event);
                            };
                          }
                          process(inputs,outputs,parameters){
                            const result=super.process(inputs,outputs,parameters),capture=this.capture;
                            if(capture){
                              let peak=0;
                              for(const channel of outputs[0])for(const value of channel)peak=Math.max(peak,Math.abs(value));
                              // First capture starts with the first audible oscillator block.
                              // Subsequent captures must include every block, even silence.
                              if(!capture.warm||peak>.03){
                                capture.warm=false;capture.peaks.push(peak);
                                if(capture.peaks.length===capture.blockCount){
                                  this.port.postMessage({typeProbeId:capture.id,peaks:capture.peaks});
                                  this.capture=null;
                                }
                              }
                            }
                            return result;
                          }
                        }
                        registerProcessor("rhythm-grid-fx",RhythmGridFXProbe);
                    """)
                    module='c.audioWorklet.addModule("./rhythm-fx.js")'
                    self.assertIn(module,response.text())
                    probe='c.audioWorklet.addModule(URL.createObjectURL(new Blob(['+json.dumps(source)+'],{type:"text/javascript"})))'
                    route.fulfill(response=response,body=response.text().replace(module,probe))
                page.route("**/lab.js",instrument)
                page.route("**/audio.js",instrument_audio_module)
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
                self.assertGreater(max(dry),.03)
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
