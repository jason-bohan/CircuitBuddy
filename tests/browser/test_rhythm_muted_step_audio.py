"""Muted stock tracks remain playable from Velocity, Gate and Probability."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class MutedStepPerformance(unittest.TestCase):
    def test_muted_steps_play_manually_without_resuming_sequence(self):
        from playwright.sync_api import expect, sync_playwright

        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                    args=["--mute-audio", "--autoplay-policy=no-user-gesture-required", "--no-sandbox"],
                ) as browser:
                    page = browser.new_page()

                    def instrument(route):
                        response = route.fetch()
                        route.fulfill(response=response, body=response.text() + """
                            steps=steps.map(()=>({on:false,velocity:96,repeats:1}));
                            steps[0]={on:true,velocity:43,repeats:1,probability:1,sampleFlip:2,samplePitch:12,gate:2};
                            steps[1]={on:true,velocity:70,repeats:1,muted:true};
                            steps[3]={on:true,velocity:77,repeats:1,samplePitch:-12};
                            steps[stride]={on:true,velocity:62,repeats:1};
                            tracks[0].sampleMode="gated";patternLength=8;$("tempo").value=120;render();
                            const hits=[],send=rig.drum.bind(rig);
                            rig.drum=(...args)=>{hits.push(structuredClone(args));return send(...args);};
                            window.mutedProbe={
                              hits,delayed:false,
                              delayNext(){
                                this.delayed=false;
                                const original=rig.enable.bind(rig),probe=this;
                                rig.enable=(...args)=>{
                                  rig.enable=original;
                                  return new Promise((resolve,reject)=>{
                                    original(...args).then(()=>{
                                      probe.delayed=true;probe.release=resolve;
                                    },reject);
                                  });
                                };
                              },
                              snapshot:()=>({steps:structuredClone(steps),tracks:structuredClone(tracks),unsaved,saved:localStorage.getItem(storage)}),
                              async setup(){await enable();Math.random=()=>.99;
                                // Distinct test signal at Sample 3. The real rig plays it;
                                // re-render the actual received arguments offline for PCM assertions.
                                const buffer=rig.ctx.createBuffer(1,48000,48000),x=buffer.getChannelData(0);
                                for(let i=0;i<x.length;i++)x[i]=.5*Math.sin(2*Math.PI*200*i/48000);
                                rig.drums[2]=buffer;
                              },
                              async pcm(args){
                                const rate=48000,ctx=new OfflineAudioContext(1,rate,rate);
                                const probe=new rig.constructor({stockSampleTuning:()=>true});
                                probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);
                                probe.drums=rig.drums;
                                probe.drum(args[0],args[1],0,args[3],args[4],args[5]);
                                const data=(await ctx.startRendering()).getChannelData(0);
                                const rms=(a,b)=>Math.sqrt(data.slice(a*rate,b*rate).reduce((sum,x)=>sum+x*x,0)/((b-a)*rate));
                                let crossings=0;for(let i=4800;i<7200;i++)if(data[i-1]<0&&data[i]>=0)crossings++;
                                return [rms(.07,.17),rms(.3,.4),crossings];
                              }
                            };
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.evaluate("mutedProbe.setup()")
                    page.locator("#mixerKey").click()
                    page.locator("#grid .pad").nth(0).click()
                    page.locator("#panelMixer").get_by_role("button", name="Back to editor").click()
                    page.locator("#save").click()
                    expect(page.locator("#status")).to_have_text("Saved in this browser")
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    before = page.evaluate("mutedProbe.snapshot()")
                    self.assertTrue(before["tracks"][0]["mute"])
                    self.assertFalse(before["unsaved"])
                    page.locator("#play").click()
                    page.wait_for_function("mutedProbe.hits.filter(x=>x[4]===1).length>=2")
                    self.assertEqual(page.evaluate("mutedProbe.hits.filter(x=>x[4]===0)"), [])
                    for name, key, shift in [
                        ("Step Velocity", "#velocityKey", False),
                        ("Step Gate", "#gateKey", False),
                        ("Step Probability", "#patternSettingsKey", True),
                    ]:
                        page.locator(key).click(modifiers=["Shift"] if shift else [])
                        grid = page.get_by_role("group", name=name, exact=True)
                        expect(grid).to_be_visible()
                        expect(grid.get_by_role("button", name="Step 1", exact=True)).to_have_attribute("data-manual-step", "true")
                        expect(page.locator("#viewInfo")).to_contain_text("Track muted · Tap hits to play")
                        start = page.evaluate("mutedProbe.hits.filter(x=>x[4]===0).length")
                        grid.get_by_role("button", name="Step 1", exact=True).click()
                        page.wait_for_function("n=>mutedProbe.hits.filter(x=>x[4]===0).length===n+1", arg=start, timeout=2000)
                        hit = page.evaluate("mutedProbe.hits.filter(x=>x[4]===0).at(-1)")
                        self.assertEqual((hit[0],hit[1],hit[4]), (2,43,0))
                        self.assertEqual(hit[5]["mode"], "gated")
                        self.assertEqual(hit[5]["semitones"], 12)
                        self.assertAlmostEqual(hit[5]["gateSeconds"], .25)
                        rms, tail, crossings = page.evaluate("args=>mutedProbe.pcm(args)", hit)
                        self.assertGreater(rms, .01)
                        self.assertLess(tail, .0001)
                        self.assertAlmostEqual(crossings, 20, delta=2)  # octave up from 200 Hz
                        grid.get_by_role("button", name="Step 2", exact=True).click()
                        grid.get_by_role("button", name="Step 3", exact=True).click()
                        page.wait_for_timeout(150)
                        self.assertEqual(page.evaluate("mutedProbe.hits.filter(x=>x[4]===0).length"), start+1)
                    # A second played pad must not be suppressed by the first's
                    # held edit owner, and keyboard auto-repeat is not another hit.
                    step1 = grid.get_by_role("button", name="Step 1", exact=True)
                    step4 = grid.get_by_role("button", name="Step 4", exact=True)
                    count = page.evaluate("mutedProbe.hits.filter(x=>x[4]===0).length")
                    step1.focus()
                    page.keyboard.down("Space")
                    page.keyboard.down("Space")
                    step4.click()
                    page.keyboard.up("Space")
                    page.wait_for_function("n=>mutedProbe.hits.filter(x=>x[4]===0).length===n+2", arg=count)
                    self.assertEqual(page.evaluate("mutedProbe.hits.filter(x=>x[4]===0).slice(-2).map(x=>x[1])"), [43,77])
                    self.assertEqual(page.evaluate("mutedProbe.snapshot()"), before)
                    # A fast browser can finish the manual taps before the other lane's
                    # next pattern cycle. Wait for an actual third sequenced hit; do
                    # not allow a stopped or accidentally unmuted transport to pass.
                    page.wait_for_function("mutedProbe.hits.filter(x=>x[4]===1).length>=3", timeout=6000)
                    self.assertEqual(page.evaluate("mutedProbe.hits.filter(x=>x[4]===0).length"), count+2)
                    self.assertEqual(page.evaluate("mutedProbe.snapshot()"), before)
                    expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
                    page.locator("#play").click()
                    # A pending audio initialization cannot leak a hit into a
                    # different editor, even if the player comes straight back.
                    page.evaluate("mutedProbe.delayNext()")
                    count = page.evaluate("mutedProbe.hits.filter(x=>x[4]===0).length")
                    step1.click()
                    page.wait_for_function("mutedProbe.delayed")
                    page.locator("#velocityKey").click()
                    page.locator("#patternSettingsKey").click(modifiers=["Shift"])
                    expect(grid).to_be_visible()
                    page.evaluate("mutedProbe.release()")
                    page.wait_for_timeout(200)
                    self.assertEqual(page.evaluate("mutedProbe.hits.filter(x=>x[4]===0).length"), count)
                    # A fresh stopped-pad tap remains playable.
                    step1.click()
                    page.wait_for_function("n=>mutedProbe.hits.filter(x=>x[4]===0).length===n+1", arg=count)
                    self.assertEqual(page.evaluate("mutedProbe.snapshot()"), before)
            finally:
                server.shutdown()
                thread.join(timeout=2)
