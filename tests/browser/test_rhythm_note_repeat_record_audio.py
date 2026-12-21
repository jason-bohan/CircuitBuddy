"""An armed Drum Pads roll survives save/reopen as sequenced micro steps."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmNoteRepeatRecord(unittest.TestCase):
    def test_latched_roll_overwrites_its_lane_and_plays_after_reload(self):
        from playwright.sync_api import expect, sync_playwright

        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                    args=["--mute-audio", "--autoplay-policy=no-user-gesture-required"],
                ) as browser:
                    page = browser.new_page()

                    def instrument(route):
                        response = route.fetch()
                        route.fulfill(response=response, body=response.text() + """
                            steps=steps.map(()=>({on:false,velocity:96,repeats:1}));
                            patternLength=16;$("tempo").value=60;
                            Object.assign(tracks[0],{stockStepLength:16,stockStart:5,stockEnd:6});
                            Object.assign(tracks[1],{stockStepLength:16,stockStart:9,stockEnd:9});
                            for(const n of [5,6,73])steps[n]={on:true,velocity:51,repeats:1,microSteps:63,gate:2};
                            const hits=[],play=rig.drum.bind(rig),cancel=rig.cancelDrum.bind(rig),sources=new WeakMap();
                            rig.drum=(...args)=>{
                              const source=play(...args),hit={args,cancelled:false};
                              hits.push(hit);if(source)sources.set(source,hit);return source;
                            };
                            rig.cancelDrum=source=>{if(sources.has(source))sources.get(source).cancelled=true;return cancel(source);};
                            window.rollProbe={hits,state:()=>steps,now:()=>rig.ctx.currentTime,
                              pressOnSix:()=>{
                                const now=rig.ctx?.currentTime;
                                const v=drumPadStepClock.lanes[0].findLast(x=>x.at<=now);
                                if(v?.column!==5||now-v.at>.012)return false;
                                liveDrumPads[0].dispatchEvent(new PointerEvent("pointerdown",
                                  {button:0,pointerId:55,pointerType:"touch",pressure:.5}));
                                return true;
                              },
                              release:()=>liveDrumPads[0].dispatchEvent(new PointerEvent("pointerup",{pointerId:55})),
                              async heard(args){
                                const c=new OfflineAudioContext(1,12000,48000);
                                const probe=new rig.constructor({stockSampleTuning:()=>true});
                                probe.ctx=c;probe.filter=c.createGain();probe.filter.connect(c.destination);
                                probe.drums=Array.from({length:8},(_,i)=>probe.makeDrum(i));
                                probe.drum(args[0],args[1],0,args[3],args[4],args[5]);
                                const pcm=(await c.startRendering()).getChannelData(0);
                                return pcm.slice(0,1200).reduce((sum,x)=>sum+x*x,0);
                              }};
                            render();
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("#sampleRecKey").click(modifiers=["Shift"])
                    rack = page.get_by_role("group", name="Live Drum Pads")
                    rack.get_by_role("button", name="Latch repeat rate").click()
                    rack.get_by_role("button", name="1/8", exact=True).click()
                    play, record = page.locator("#play"), page.locator("#recordOrgan")
                    record.click()
                    before = page.evaluate("rollProbe.state()")
                    play.click()
                    page.wait_for_function("rollProbe.pressOnSix()", polling=4)
                    page.wait_for_function("""rollProbe.hits.filter(h=>h.args[4]===0&&h.args[1]===64&&
                        h.args[2]<=rollProbe.now()&&!h.cancelled).length>=3""")
                    page.evaluate("rollProbe.release()")
                    play.click()
                    changed = page.evaluate("rollProbe.state()")
                    self.assertEqual([i for i, hit in enumerate(changed) if hit != before[i]], [5, 6])
                    self.assertEqual(changed[5], {**before[5], "velocity": 64, "microSteps": 1})
                    self.assertFalse(changed[6]["on"], "the silent step between repeat attacks must be overwritten")
                    self.assertNotIn("microSteps", changed[6])
                    expect(record).to_have_attribute("aria-pressed", "false")
                    self.assertFalse(page.evaluate("Boolean(localStorage.getItem('circuitbuddy.pattern.v3'))"))

                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    self.assertEqual(page.evaluate("rollProbe.state()"), changed)
                    play.click()
                    page.wait_for_function("""rollProbe.hits.filter(h=>h.args[4]===0&&h.args[1]===64&&
                      h.args[2]<=rollProbe.now()&&!h.cancelled).length>=3""")
                    play.click()
                    hits = page.evaluate("rollProbe.hits.filter(h=>h.args[4]===0&&!h.cancelled).slice(0,3).map(h=>h.args)")
                    self.assertEqual([a[1] for a in hits], [64] * 3)
                    for first, second in zip(hits, hits[1:]):
                        self.assertAlmostEqual(second[2] - first[2], .5, delta=.01)
                    self.assertGreater(page.evaluate("a=>rollProbe.heard(a)", hits[0]), .01)
            finally:
                server.shutdown()
                thread.join(timeout=2)
