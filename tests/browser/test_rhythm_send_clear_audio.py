"""Clear only the selected stock FX send automation without modifying base."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_SENDS_TEST") == "1", "opt-in Chromium Rhythm")
class SendClearAutomation(unittest.TestCase):
    def test_clear_each_send_across_hidden_steps_and_cancel_audio(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            before=call(url)
            pattern=before["pattern"]
            pattern["bpm"]=40
            pattern["patternLength"]=32
            pattern["tracks"][0].update(stockStepLength=32,stockDelaySend=20,stockReverbSend=12)
            pattern["tracks"][1]["stockDelaySend"]=35
            pattern["steps"]=[{"on":False,"velocity":96,"repeats":1} for _ in range(512)]
            pattern["steps"][0]={"on":True,"velocity":96,"repeats":1,
                                 "stockMixerAutomation":{"delay":0,"reverb":127,"volume":80,"pan":20},
                                 "stockMacroAutomation":{"0":80}}
            pattern["steps"][31]["stockMixerAutomation"]={"delay":127,"reverb":100}
            pattern["steps"][64]["stockMixerAutomation"]={"delay":53,"reverb":44}
            call(url,{"revision":before["revision"],"pattern":pattern})
            old=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()

                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                      const sendResets=[],setSend=rig.setRhythmSends.bind(rig);
                      rig.setRhythmSends=(lane,sends)=>{sendResets.push([lane,sends]);setSend(lane,sends);};
                      window.sendClearProbe={resets:sendResets,snapshot:()=>structuredClone({steps,tracks,laneMix}),
                        async pcm(kind,mode){
                          const rate=48000,ctx=new OfflineAudioContext(2,rate,rate),probe=new rig.constructor();
                          probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);probe.tempo(120);
                          const base=kind==='delay'?20:12;
                          probe.setRhythmSends(0,{[kind]:base});
                          if(mode!=='base'){
                            probe.scheduleRhythmMix(0,{[kind]:0},.1);
                            probe.scheduleRhythmMix(0,{[kind]:127},.3);
                          }
                          if(mode==='clear')ctx.suspend(.2).then(()=>{probe.setRhythmSends(0,{[kind]:base});return ctx.resume();});
                          const osc=ctx.createOscillator(),amp=ctx.createGain();
                          osc.frequency.value=700;amp.gain.value=.2;osc.connect(amp).connect(probe.rhythmMixer.input(ctx,probe.filter,0));
                          osc.start(.4);osc.stop(.415);
                          const out=await ctx.startRendering();return Array.from(out.getChannelData(0));
                        }};
                    """)

                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                initial=page.evaluate("sendClearProbe.snapshot()")
                page.locator("#fxView").click()
                play=page.locator("#play")
                clear=page.locator("#clearKey")
                delay=page.get_by_label("Track 1 delay send",exact=True)
                play.click()
                expect(delay).to_have_value("0")
                record=page.locator("#recordOrgan")
                record.click()
                clear.hover()
                page.mouse.down()
                delay.press("ArrowLeft")
                expect(page.locator("#status")).to_contain_text("Disarm FX sends automation")
                page.mouse.up()
                record.click()
                self.assertEqual(page.evaluate("sendClearProbe.snapshot()"),initial)
                clear.hover()
                page.mouse.down()
                delay.press("ArrowLeft")
                expect(delay).to_have_value("20")
                expect(delay.locator("..")).to_have_attribute("data-stock-mixer-clear","automation")
                page.mouse.up()
                changed=page.evaluate("sendClearProbe.snapshot()")
                self.assertEqual(changed["steps"][0]["stockMixerAutomation"],{"reverb":127,"volume":80,"pan":20})
                self.assertEqual(changed["steps"][31]["stockMixerAutomation"],{"reverb":100})
                self.assertEqual(changed["steps"][64],initial["steps"][64])
                self.assertEqual(changed["tracks"],initial["tracks"])
                page.get_by_role("button",name="Pad 18 · Small Room Reverb").click()
                reverb=page.get_by_label("Track 1 reverb send",exact=True)
                expect(reverb).to_have_value("127")
                clear.hover()
                page.mouse.down()
                reverb.press("ArrowRight")
                expect(reverb).to_have_value("12")
                expect(reverb.locator("..")).to_have_attribute("data-stock-mixer-clear","automation")
                page.mouse.up()
                erased=page.evaluate("sendClearProbe.snapshot()")
                self.assertEqual(erased["steps"][0]["stockMixerAutomation"],{"volume":80,"pan":20})
                self.assertEqual(erased["steps"][0]["stockMacroAutomation"],{"0":80})
                self.assertNotIn("stockMixerAutomation",erased["steps"][31])
                self.assertEqual(erased["steps"][64],initial["steps"][64])
                self.assertEqual(erased["tracks"],initial["tracks"])
                self.assertIn([0,{"delay":20}],page.evaluate("sendClearProbe.resets"))
                self.assertIn([0,{"reverb":12}],page.evaluate("sendClearProbe.resets"))
                play.click()
                self.assertEqual(call(url)["pattern"],old)
                for kind in ("delay","reverb"):
                    base,loud,restored=page.evaluate("kind=>Promise.all(['base','auto','clear'].map(mode=>sendClearProbe.pcm(kind,mode)))",kind)
                    self.assertGreater(max(abs(a-b) for a,b in zip(base,loud)),.003)
                    self.assertLess(max(abs(a-b) for a,b in zip(base,restored)),.001)
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["steps"],erased["steps"])
