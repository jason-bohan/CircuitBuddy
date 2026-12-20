"""The stock 16-pad Velocity editor drives real Chromium sample amplitude."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmStepVelocity(unittest.TestCase):
    def test_velocity_meter_ghost_hits_and_sequenced_pcm(self):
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
                            steps[0]={on:true,velocity:43,repeats:1,gate:2};
                            steps[1]={on:true,velocity:120,repeats:1};
                            steps[stride]={on:true,velocity:61,repeats:1};
                            tracks[0].sound=1;patternLength=8;$("tempo").value=120;render();
                            const hits=[];
                            const drum=rig.drum.bind(rig);
                            rig.drum=(...args)=>{hits.push(args);return drum(...args);};
                            window.stepVelProbe={
                              hits, snapshot:()=>[steps[0],steps[1],steps[2],steps[stride]],
                              async rms(args){
                                const rate=48000,ctx=new OfflineAudioContext(1,12000,rate);
                                const probe=new rig.constructor({stockSampleTuning:()=>true});
                                probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);
                                const sample=ctx.createBuffer(1,9600,rate),pcm=sample.getChannelData(0);
                                for(let i=0;i<pcm.length;i++)pcm[i]=.25*Math.sin(2*Math.PI*440*i/rate);
                                probe.drums=Array(8).fill(sample);
                                probe.drum(args[0],args[1],0,args[3],args[4],args[5]);
                                const out=(await ctx.startRendering()).getChannelData(0).slice(1500,6000);
                                return Math.sqrt(out.reduce((sum,x)=>sum+x*x,0)/out.length);
                              }
                            };
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    button = page.locator("#velocityKey")
                    button.click()
                    grid = page.get_by_role("group", name="Step Velocity", exact=True)
                    expect(grid).to_be_visible()
                    step = lambda n: grid.get_by_role("button", name=f"Step {n}", exact=True)
                    level = lambda n: grid.get_by_role("button", name=f"Velocity {n}", exact=True)
                    expect(grid.locator("[data-velocity-lit=full]")).to_have_count(5)
                    expect(level(48)).to_have_attribute("data-velocity-lit", "partial")
                    step(1).click()
                    page.wait_for_function("stepVelProbe.hits.some(x=>x[1]===43)")
                    self.assertEqual(page.evaluate("stepVelProbe.snapshot()[0].velocity"), 43)
                    level(127).click()
                    expect(grid.locator("[data-velocity-lit=full]")).to_have_count(16)
                    level(40).click()
                    expect(grid.locator("[data-velocity-lit=full]")).to_have_count(5)

                    step(3).click()
                    expect(grid.locator("[data-velocity-lit=full]")).to_have_count(0)
                    level(8).click()
                    self.assertFalse(page.evaluate("stepVelProbe.snapshot()[2].on"))
                    step(3).focus()
                    page.keyboard.down("Space")
                    level(8).click()
                    page.keyboard.up("Space")
                    snapshot = page.evaluate("stepVelProbe.snapshot()")
                    self.assertEqual([s["velocity"] for s in snapshot], [40, 120, 8, 61])
                    self.assertTrue(snapshot[2]["on"])
                    self.assertEqual(snapshot[0]["gate"], 2)

                    page.locator("#save").click()
                    expect(page.locator("#status")).to_have_text("Saved in this browser")
                    step(1).click()
                    level(127).click()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    self.assertEqual(page.evaluate("stepVelProbe.snapshot()"), snapshot)
                    button.click(modifiers=["Shift"])
                    page.evaluate("stepVelProbe.hits.length=0")
                    play = page.locator("#play")
                    play.click()
                    page.wait_for_function("stepVelProbe.hits.some(x=>x[4]===0&&x[1]===8)")
                    play.click()
                    a, b, ghost = page.evaluate("stepVelProbe.hits.filter(x=>x[4]===0).slice(0,3)")
                    self.assertEqual([x[1] for x in (a, b, ghost)], [40, 120, 8])
                    quiet, loud = [page.evaluate("x=>stepVelProbe.rms(x)", x) for x in (a, b)]
                    self.assertGreater(quiet, .005)
                    self.assertAlmostEqual(loud / quiet, 3, delta=.02)
                    # A running pattern cannot be edited from a stale selection.
                    if not grid.is_visible():
                        button.click()
                    play.click()
                    level(64).click()
                    expect(page.locator("#status")).to_have_text(
                        "Hold a step to set its velocity during playback."
                    )
                    self.assertEqual(page.evaluate("stepVelProbe.snapshot()"), snapshot)
                    step(2).focus()
                    page.keyboard.down("Space")
                    self.assertTrue(step(2).evaluate("el=>el.classList.contains('velocity-held')"))
                    level(64).click()
                    page.keyboard.up("Space")
                    self.assertEqual(page.evaluate("stepVelProbe.snapshot()[1].velocity"), 64)
                    play.click()
                    level(120).click()
                    self.assertEqual(page.evaluate("stepVelProbe.snapshot()"), snapshot)
                    page.locator("#sampleRecKey").click(modifiers=["Shift"])
                    live = page.get_by_role("group", name="Live Drum Pads")
                    pad = live.get_by_role("button", name="Play Track 1", exact=True)
                    pad.dispatch_event("pointerdown", {"button": 0, "pointerType": "pen", "pressure": .3,
                                                       "isPrimary": True, "pointerId": 1})
                    page.wait_for_function("stepVelProbe.hits.at(-1)[1]===96")
                    pad.dispatch_event("pointerup", {"pointerId": 1})
                    self.assertEqual(page.evaluate("stepVelProbe.snapshot()"), snapshot)
            finally:
                server.shutdown()
                thread.join(timeout=2)
