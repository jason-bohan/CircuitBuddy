"""Clear one track's Level/Pan automation, never its trigger or other fields."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class MixerClearAutomation(unittest.TestCase):
    def test_clear_level_and_pan_across_pages_restore_base_keep_neighbor(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            before=call(url)
            pattern=before["pattern"]
            pattern["bpm"]=40
            pattern["patternLength"]=32
            pattern["tracks"][0].update(stockStepLength=32,stockMixerLevel=80,stockMixerPan=25)
            pattern["tracks"][1].update(stockMixerPan=20)
            pattern["steps"]=[{"on":False,"velocity":96,"repeats":1} for _ in range(512)]
            pattern["steps"][0]={"on":True,"velocity":96,"repeats":1,"stockMixerAutomation":{"volume":0,"pan":-100},
                                 "stockMacroAutomation":{"0":80}}
            pattern["steps"][31]["stockMixerAutomation"]={"volume":10,"pan":60}
            pattern["steps"][64]={"on":True,"velocity":96,"repeats":1,
                                  "stockMixerAutomation":{"volume":50,"pan":-40}}
            call(url,{"revision":before["revision"],"pattern":pattern})
            old=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()
                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        const resets=[],set=rig.setRhythmMix.bind(rig);
                        rig.setRhythmMix=(lane,mix)=>{resets.push([lane,mix]);set(lane,mix);};
                        window.clearMixProbe={resets,snapshot:()=>structuredClone({steps,tracks,laneMix}),
                          async pcm(kind){
                            const rate=48000,ctx=new OfflineAudioContext(2,rate*.6,rate);
                            const probe=new rig.constructor({stockSampleTuning:()=>true});
                            probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);
                            const base=kind==="volume"?{volume:80}:{pan:.25};
                            probe.setRhythmMix(0,base);
                            const osc=ctx.createOscillator();osc.frequency.value=500;
                            osc.connect(probe.rhythmMixer.input(ctx,probe.filter,0));osc.start();
                            probe.scheduleRhythmMix(0,kind==="volume"?{volume:0}:{pan:-1},.1);
                            probe.scheduleRhythmMix(0,kind==="volume"?{volume:10}:{pan:1},.3);
                            ctx.suspend(.2).then(()=>{probe.setRhythmMix(0,base);return ctx.resume();});
                            const out=await ctx.startRendering();
                            return [.07,.17,.45].map(t=>[0,1].map(c=>{
                              const data=out.getChannelData(c),i=Math.round(t*rate);
                              return Math.sqrt(data.slice(i,i+480).reduce((a,x)=>a+x*x,0)/480);
                            }));
                          }};
                    """)
                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                initial=page.evaluate("clearMixProbe.snapshot()")
                page.locator("#mixerKey").click()
                play=page.locator("#play")
                clear=page.locator("#clearKey")
                level=page.get_by_label("Track 1 level",exact=True)
                play.click()
                expect(level).to_have_value("0")
                # At the hard stop, the Clear chord must still erase the Level lane.
                clear.hover()
                page.mouse.down()
                level.press("ArrowLeft")
                expect(level).to_have_value("80")
                expect(level.locator("..")).to_have_attribute("data-stock-mixer-clear","automation")
                page.mouse.up()
                after_level=page.evaluate("clearMixProbe.snapshot()")
                self.assertEqual(after_level["steps"][0]["stockMixerAutomation"],{"pan":-100})
                self.assertEqual(after_level["steps"][31]["stockMixerAutomation"],{"pan":60})
                self.assertEqual(after_level["steps"][0]["stockMacroAutomation"],{"0":80})
                self.assertEqual(after_level["tracks"],initial["tracks"])
                self.assertEqual(after_level["steps"][64],initial["steps"][64])
                page.locator("#first").click()
                pan=page.get_by_label("Track 1 pan",exact=True)
                expect(pan).to_have_value("-100")
                clear.hover()
                page.mouse.down()
                pan.press("ArrowLeft")
                expect(pan).to_have_value("25")
                expect(pan.locator("..")).to_have_attribute("data-stock-mixer-clear","automation")
                pan.press("ArrowRight")
                expect(pan).to_have_value("25")  # do not accidentally center during one erase
                page.mouse.up()
                erased=page.evaluate("clearMixProbe.snapshot()")
                for col in (0,31):
                    self.assertNotIn("stockMixerAutomation",erased["steps"][col])
                self.assertEqual(erased["steps"][0]["stockMacroAutomation"],{"0":80})
                self.assertEqual(erased["tracks"],initial["tracks"])
                self.assertEqual(erased["steps"][64],initial["steps"][64])
                second=page.get_by_label("Track 2 pan",exact=True)
                clear.hover()
                page.mouse.down()
                second.press("ArrowRight")
                expect(second).to_have_value("0")
                expect(second.locator("..")).to_have_attribute("data-stock-mixer-clear","center")
                page.mouse.up()
                final=page.evaluate("clearMixProbe.snapshot()")
                self.assertEqual(final["steps"][64],initial["steps"][64])
                self.assertEqual(final["laneMix"][1]["pan"],0)
                play.click()
                self.assertEqual(call(url)["pattern"],old)
                for kind in ("volume","pan"):
                    base,automated,restored=page.evaluate("kind=>clearMixProbe.pcm(kind)",kind)
                    if kind=="volume":
                        self.assertLess(max(automated),max(base)*.02)
                    else:
                        self.assertLess(automated[1],automated[0]*.02)
                    for a,b in zip(base,restored):
                        self.assertAlmostEqual(a,b,delta=.02)
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["steps"],final["steps"])
