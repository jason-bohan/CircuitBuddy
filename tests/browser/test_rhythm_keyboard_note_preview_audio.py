"""Stock step auditions use the programmed sound, not the track default."""
import os
import tempfile
import unittest

from test_rhythm_grid_fx_pack_audio import setup_card
from test_song_simulator import call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class StockStepPreview(unittest.TestCase):
    def test_held_note_uses_flip_gate_and_inherited_macro_mixer_points(self):
        self.check_preview("note")

    def test_stopped_velocity_auditions_flip_and_mixer_without_macro_points(self):
        self.check_preview("velocity")

    def test_armed_gate_auditions_saved_note_at_lane_rate(self):
        self.check_preview("gate")

    def check_preview(self, view):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            setup_card(card, url)
            before = call(url)
            pattern = before["pattern"]
            pattern["bpm"] = 120
            pattern["engine"] = "WTS"
            pattern["tracks"][0].update(sound=0, sampleMode="gated", stockPlayOrder="reverse",
                                        stockStepLength=16, stockStart=0, stockEnd=4,
                                        stockSyncRate=4 if view == "note" else 2,
                                        stockMixerLevel=80, stockMixerPan=20)
            pattern["tracks"][0]["macro"] = [64, 0, 127, 64, 0, 0, 127, 0]
            pattern["steps"] = [{"on": False, "velocity": 96, "repeats": 1} for _ in range(512)]
            pattern["steps"][4].update(stockMacroAutomation={"0": 127},
                                      stockMixerAutomation={"volume": 100, "pan": -100,
                                                            "delay": 0, "reverb": 0})
            if view == "velocity":
                del pattern["steps"][4]["stockMacroAutomation"]
            pattern["steps"][1] = {"on": True, "velocity": 110, "repeats": 1, "sampleFlip": 1,
                                   "samplePitch": 12, "gate": 1}
            pattern["steps"][0] = {"on": True, "velocity": 127, "repeats": 1, "samplePitch": 0,
                                   "stockMixerAutomation": {"volume": 0}}
            call(url, {"revision": before["revision"], "pattern": pattern})
            original = call(url)["pattern"]
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()

                def instrument(route):
                    response = route.fetch()
                    route.fulfill(response=response, body=response.text() + """
                      const notePreviewHits=[],drum=rig.drum.bind(rig);
                      rig.drum=(...args)=>{notePreviewHits.push(structuredClone(args));return drum(...args);};
                      window.notePreviewProbe={hits:notePreviewHits,snapshot:()=>structuredClone({tracks,steps,laneMix}),
                        async pcm(hits){
                          const rate=48000,ctx=new OfflineAudioContext(2,rate,rate);
                          const probe=new rig.constructor({stockSampleTuning:()=>true});
                          probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);
                          probe.drums=[150,100].map(freq=>{const b=ctx.createBuffer(1,rate*2,rate),d=b.getChannelData(0);
                            for(let i=0;i<d.length;i++)d[i]=.35*Math.sin(i/rate*2*Math.PI*freq);return b;});
                          probe.setRhythmMix(0,{volume:80,pan:.2});probe.tempo(120);
                          for(const [i,at] of [.01,.55].entries()){
                            const h=hits[i];probe.drum(h[0],h[1],at,h[3],h[4],h[5]);}
                          const pcm=await ctx.startRendering();
                          const rms=(start,end)=>[0,1].map(c=>{
                            const d=pcm.getChannelData(c).slice(Math.round(start*rate),Math.round(end*rate));
                            return Math.sqrt(d.reduce((a,x)=>a+x*x,0)/d.length);
                          });
                          const left=pcm.getChannelData(0),crossings=[];
                          for(let i=1440;i<4800;i++)if(left[i-1]<0&&left[i]>=0)
                            crossings.push(i-1-left[i-1]/(left[i]-left[i-1]));
                          const after=.01+hits[0][5].gateSeconds+.08;
                          return {freq:rate*(crossings.length-1)/(crossings.at(-1)-crossings[0]),
                            attack:rms(.03,.10),afterGate:rms(after,after+.07),silent:rms(.57,.67)};
                        }};
                    """)

                page.route("**/lab.js", instrument)
                page.goto(url + "/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 2")
                if view == "note":
                    page.locator("#seqView").click()
                    grid = page.get_by_role("group", name="Stock Note keyboard")
                else:
                    page.locator("#velocityKey" if view == "velocity" else "#gateKey").click()
                    grid = page.get_by_role("group", name="Step Velocity" if view == "velocity" else "Step Gate")
                    if view == "gate":
                        page.get_by_role("button", name="Arm Macro automation", exact=True).click()
                expect(grid).to_be_visible()
                initial = page.evaluate("notePreviewProbe.snapshot()")
                for step, count in [(1, 1), (0, 2)]:
                    if view == "note":
                        pad = grid.locator(f'[data-note-step="{step}"]')
                        pad.dispatch_event("pointerdown", {"pointerId": 28, "button": 0, "pointerType": "touch"})
                        page.wait_for_function("n=>notePreviewProbe.hits.length===n", arg=count)
                        pad.dispatch_event("pointerup", {"pointerId": 28, "button": 0, "pointerType": "touch"})
                    else:
                        pad = grid.get_by_role("button", name=f"Step {step + 1}", exact=True)
                        pad.focus()
                        page.keyboard.down("Space")
                        page.wait_for_function("n=>notePreviewProbe.hits.length===n", arg=count)
                        page.keyboard.up("Space")
                hits = page.evaluate("notePreviewProbe.hits")
                self.assertEqual(hits[0][0:2], [1, 110])
                self.assertEqual(hits[0][3][0], 64 if view == "velocity" else 127)
                self.assertEqual(hits[0][5]["semitones"], 12)
                self.assertAlmostEqual(hits[0][5]["gateSeconds"], .125 if view == "note" else .25, places=4)
                self.assertEqual(hits[0][5]["previewMix"], {"volume": 100, "pan": -1, "delay": 0, "reverb": 0})
                self.assertEqual(hits[1][5]["previewMix"]["volume"], 0)
                pcm = page.evaluate("hits=>notePreviewProbe.pcm(hits)", hits)
                self.assertAlmostEqual(pcm["freq"], 200 if view == "velocity" else 400, delta=1)
                self.assertGreater(pcm["attack"][0], .05)
                self.assertLess(pcm["attack"][1], .00001)
                self.assertLess(max(pcm["afterGate"]), .00001)
                self.assertLess(max(pcm["silent"]), .00001)
                self.assertEqual(page.evaluate("notePreviewProbe.snapshot()"), initial)
                self.assertEqual(call(url)["pattern"], original)
