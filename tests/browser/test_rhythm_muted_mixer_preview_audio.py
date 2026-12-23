"""Manual muted hits audition their own saved mixer points with independent PCM."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class MutedMixerPreview(unittest.TestCase):
    def test_muted_step_preview_volume_pan_sends_and_overlap(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card,url)
            before=call(url)
            pattern=before["pattern"]
            pattern["bpm"]=120
            pattern["tracks"][0].update(mute=True,sampleMode="gated",stockMixerLevel=80,stockMixerPan=20)
            pattern["tracks"][0]["macro"]=[64,0,127,64,0,0,127,0]
            pattern["steps"]=[{"on":False,"velocity":96,"repeats":1} for _ in range(512)]
            pattern["steps"][0]={"on":True,"velocity":127,"repeats":1,"gate":1,
                                 "stockMixerAutomation":{"volume":100,"pan":-100,"delay":127,"reverb":0}}
            pattern["steps"][1]={"on":True,"velocity":127,"repeats":1,"gate":1,"sampleFlip":1,
                                 "stockMixerAutomation":{"pan":100,"delay":0}}
            pattern["steps"][2]={"on":True,"velocity":127,"repeats":1,"gate":1,
                                 "stockMixerAutomation":{"volume":0}}
            pattern["steps"][64]={"on":True,"velocity":88,"repeats":1}
            call(url,{"revision":before["revision"],"pattern":pattern})
            old=call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,args=["--mute-audio"]) as browser:
                page=browser.new_page()

                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
                      const mutedMixHits=[],drum=rig.drum.bind(rig);
                      rig.drum=(...args)=>{mutedMixHits.push(structuredClone(args));return drum(...args);};
                      window.mutedMixProbe={hits:mutedMixHits,snapshot:()=>structuredClone({tracks,steps,laneMix}),
                        async pcm(hits){
                          const rate=48000,ctx=new OfflineAudioContext(2,rate,rate),probe=new rig.constructor({stockSampleTuning:()=>true});
                          probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);probe.tempo(120);
                          probe.drums=[200,400].map(freq=>{const b=ctx.createBuffer(1,rate,rate),d=b.getChannelData(0);
                            for(let i=0;i<rate;i++)d[i]=.3*Math.sin(i/rate*2*Math.PI*freq);return b;});
                          probe.setRhythmMix(0,{volume:80,pan:.2});
                          for(const [i,at] of [.01,.05,.08].entries()){
                            const h=hits[i];probe.drum(h[0],h[1],at,h[3],h[4],h[5]);
                          }
                          probe.drum(0,127,.6,hits[0][3],0,{mode:"gated",gateSeconds:.125});
                          const out=await ctx.startRendering();
                          const rms=(start,end)=>[0,1].map(c=>{
                            const data=out.getChannelData(c).slice(Math.round(start*rate),Math.round(end*rate));
                            return Math.sqrt(data.reduce((a,x)=>a+x*x,0)/data.length);
                          });
                          return {left:rms(.025,.045),overlap:rms(.075,.105),right:rms(.145,.17),silent:rms(.19,.22),echo:rms(.29,.32),base:rms(.63,.66)};
                        }};
                    """)

                page.route("**/lab.js",instrument)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                initial=page.evaluate("mutedMixProbe.snapshot()")
                page.locator("#play").click()
                page.wait_for_function("mutedMixProbe.hits.some(a=>a[4]===1)")
                self.assertFalse(page.evaluate("mutedMixProbe.hits.some(a=>a[4]===0)"))
                page.locator("#velocityKey").click()
                grid=page.get_by_role("group",name="Step Velocity")
                for i in range(1,4):
                    grid.get_by_role("button",name=f"Step {i}",exact=True).click()
                    page.wait_for_function("n=>mutedMixProbe.hits.filter(a=>a[4]===0).length===n",arg=i)
                hits=page.evaluate("mutedMixProbe.hits.filter(a=>a[4]===0)")
                self.assertEqual(hits[0][5]["previewMix"],{"volume":100,"pan":-1,"delay":127,"reverb":0})
                self.assertEqual(hits[1][5]["previewMix"],{"volume":100,"pan":1,"delay":0,"reverb":0})
                self.assertEqual(hits[2][5]["previewMix"],{"volume":0,"pan":1,"delay":0,"reverb":0})
                rendered=page.evaluate("hits=>mutedMixProbe.pcm(hits)",hits)
                self.assertGreater(rendered["left"][0],.05)
                self.assertLess(rendered["left"][1],.00001)
                self.assertGreater(min(rendered["overlap"]),.05)
                self.assertLess(rendered["right"][0],.00001)
                self.assertGreater(rendered["right"][1],.05)
                self.assertLess(max(rendered["silent"]),.00001)
                self.assertGreater(rendered["echo"][0],.01)
                self.assertLess(rendered["echo"][1],.00001)
                self.assertGreater(min(rendered["base"]),.05)
                self.assertGreater(rendered["base"][1],rendered["base"][0])
                self.assertEqual(page.evaluate("mutedMixProbe.snapshot()"),initial)
                page.locator("#play").click()
                self.assertEqual(call(url)["pattern"],old)
