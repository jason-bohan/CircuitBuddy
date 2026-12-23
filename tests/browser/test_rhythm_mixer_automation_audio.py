"""Stored stock mixer points schedule at lane visits, including rests."""
import os
import tempfile
import unittest
from urllib.error import HTTPError

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class MixerAutomation(unittest.TestCase):
    def test_saved_level_and_pan_automation_schedules_actual_pcm_without_changing_base(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            before=call(url)
            pattern=before["pattern"]
            pattern["bpm"]=120
            pattern["tracks"][0]["macro"]=[64,0,127,64,0,0,127,0]
            pattern["tracks"][1]["mute"]=True
            pattern["steps"]=[{"on":False,"velocity":96,"repeats":1} for _ in range(512)]
            for col in (0,2,4,6):
                pattern["steps"][col]={"on":True,"velocity":96,"repeats":1}
            for bad in ({},{"volume":128},{"pan":101},{"pan":True},{"unknown":1}):
                pattern["steps"][1]["stockMixerAutomation"]=bad
                with self.assertRaises(HTTPError) as err:
                    call(url,{"revision":before["revision"],"pattern":pattern})
                self.assertEqual(err.exception.code,400)
            pattern["steps"][1]["stockMixerAutomation"]={"volume":0,"pan":-100}
            pattern["steps"][3]["stockMixerAutomation"]={"volume":100}
            pattern["steps"][5]["stockMixerAutomation"]={"pan":100}
            pattern["steps"][64]["stockMixerAutomation"]={"volume":0}
            call(url,{"revision":before["revision"],"pattern":pattern})
            saved=call(url)["pattern"]
            R=os.getenv("CB_BROWSER_EXECUTABLE") or None
            with pw.chromium.launch(executable_path=R,args=["--mute-audio","--autoplay-policy=no-user-gesture-required"]) as browser:
                page=browser.new_page()
                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                        const points=[],scheduleMix=rig.scheduleRhythmMix.bind(rig),resetMix=rig.resetRhythmMixAutomation.bind(rig);
                        let resets=0;
                        rig.scheduleRhythmMix=(lane,mix,at)=>{points.push({lane,mix,at});scheduleMix(lane,mix,at);};
                        rig.resetRhythmMixAutomation=()=>{resets++;resetMix();};
                        window.mixAutomationProbe={points,resets:()=>resets,
                          async pcm(lane,reset){
                            const rate=48000,ctx=new OfflineAudioContext(2,rate,rate);
                            const probe=new rig.constructor({stockSampleTuning:()=>true});
                            probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);
                            const osc=ctx.createOscillator();osc.frequency.value=500;
                            osc.connect(probe.rhythmMixer.input(ctx,probe.filter,lane));osc.start();
                            const base=points[0].at-.125;
                            for(const p of points)if(p.lane===lane)probe.scheduleRhythmMix(lane,p.mix,p.at-base);
                            if(reset)ctx.suspend(.48).then(()=>{probe.resetRhythmMixAutomation();return ctx.resume();});
                            const out=await ctx.startRendering();
                            return [.08,.205,.455,.705].map(t=>
                              [0,1].map(c=>{const data=out.getChannelData(c),from=Math.round(t*rate),to=from+480;
                                return Math.sqrt(data.slice(from,to).reduce((sum,x)=>sum+x*x,0)/(to-from));}));
                          }
                        };
                    """)
                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                play=page.locator("#play")
                play.click()
                page.wait_for_function("mixAutomationProbe.points.length>=3")
                play.click()
                points=page.evaluate("mixAutomationProbe.points")
                self.assertEqual([p["lane"] for p in points],[0,0,0])
                self.assertEqual([p["mix"] for p in points],[{"volume":0,"pan":-1},{"volume":100},{"pan":1}])
                self.assertAlmostEqual(points[1]["at"]-points[0]["at"],.25,delta=.015)
                self.assertAlmostEqual(points[2]["at"]-points[1]["at"],.25,delta=.015)
                self.assertGreater(page.evaluate("mixAutomationProbe.resets()"),0)
                dry,silent,left,right=page.evaluate("mixAutomationProbe.pcm(0,false)")
                self.assertAlmostEqual(dry[0],dry[1],delta=.02)
                self.assertLess(max(silent),max(dry)*.02)
                self.assertGreater(left[0],.3)
                self.assertLess(left[1],left[0]*.02)
                self.assertGreater(right[1],.3)
                self.assertLess(right[0],right[1]*.02)
                peer=page.evaluate("mixAutomationProbe.pcm(2,false)")
                for pair in peer:
                    self.assertAlmostEqual(pair[0],dry[0],delta=.02)
                    self.assertAlmostEqual(pair[1],dry[1],delta=.02)
                reset=page.evaluate("mixAutomationProbe.pcm(0,true)")[-1]
                self.assertAlmostEqual(reset[0],dry[0],delta=.02)
                self.assertAlmostEqual(reset[1],dry[1],delta=.02)
                self.assertEqual(call(url)["pattern"],saved)
