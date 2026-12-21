"""Stock Gate UI, browser persistence, and sequenced PCM in Chromium."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class TestRhythmGate(unittest.TestCase):
    def test_step_gate_only_changes_gated_and_looped_samples(self):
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
                            steps[0].on=steps[1].on=steps[stride].on=true;
                            patternLength=8; $("tempo").value=120; render();
                            const hits=[];
                            const drum=rig.drum.bind(rig);
                            rig.drum=(...args)=>{hits.push(args);return drum(...args);};
                            window.gateProbe={
                              hits, snapshot:()=>({steps:[steps[0],steps[1],steps[2],steps[stride]],tracks}),
                              async pcm(args){
                                const rate=48000, ctx=new OfflineAudioContext(1,rate,rate);
                                const probe=new rig.constructor({stockSampleTuning:()=>true});
                                probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);
                                const sample=ctx.createBuffer(1,rate*.32,rate);
                                const pcm=sample.getChannelData(0);
                                for(let i=0;i<pcm.length;i++)pcm[i]=.4*Math.sin(2*Math.PI*180*i/rate);
                                probe.drums=Array(8).fill(sample);
                                probe.drum(args[0],args[1],0,[64,0,127,64,0,0,127,0],args[4],args[5]);
                                const data=(await ctx.startRendering()).getChannelData(0);
                                return [0.07,.17,.28,.40,.55].map(t=>{
                                  const slice=data.slice(t*rate,(t+.025)*rate);
                                  return Math.sqrt(slice.reduce((sum,x)=>sum+x*x,0)/slice.length);
                                });
                              }
                            };
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    gate = page.locator("#gateKey")
                    gate.click()
                    grid = page.get_by_role("group", name="Step Gate", exact=True)
                    expect(grid).to_be_visible()
                    step = lambda n: grid.get_by_role("button", name=f"Step {n}", exact=True)
                    length = lambda n: grid.get_by_role("button", name=f"Gate {n} steps", exact=True)
                    expect(grid.locator("[data-gate-lit=true]")).to_have_count(1)
                    length(4).click()
                    expect(grid.locator("[data-gate-lit=true]")).to_have_count(4)
                    step(2).click()
                    expect(grid.locator("[data-gate-lit=true]")).to_have_count(1)
                    step(3).click()
                    expect(length(4)).to_be_disabled()
                    expect(grid.locator("[data-gate-lit=true]")).to_have_count(0)
                    step(1).click()
                    expect(length(4)).to_have_attribute("aria-pressed", "true")

                    def mode(name):
                        mode_grid = page.get_by_role("group", name="Sample Playback Mode")
                        if not mode_grid.is_visible():
                            page.locator("#sampleKey").click(modifiers=["Shift"])
                        expect(mode_grid).to_be_visible()
                        mode_grid.get_by_role("button", name=name, exact=True).click()

                    def capture():
                        page.evaluate("gateProbe.hits.length=0")
                        page.locator("#play").click()
                        page.wait_for_function("gateProbe.hits.some(x=>x[4]===0 && x[2]>gateProbe.hits[0][2])")
                        page.locator("#play").click()
                        return page.evaluate("gateProbe.hits.filter(x=>x[4]===0).slice(0,2)")

                    mode("Gated")
                    gated = capture()
                    mode("Loop")
                    loop = capture()
                    page.locator("#save").click()
                    expect(page.locator("#status")).to_have_text("Saved in this browser")
                    mode("One Shot")
                    one_shot = capture()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    snapshot = page.evaluate("gateProbe.snapshot()")
                    self.assertEqual(snapshot["tracks"][0]["sampleMode"], "loop")
                    self.assertNotIn("sampleMode", snapshot["tracks"][1])
                    self.assertEqual(snapshot["steps"][0]["gate"], 4)
                    self.assertTrue(all("gate" not in item for item in snapshot["steps"][1:]))
                    for hits, first_tail, second_tail in [(gated, False, False), (loop, True, False),
                                                         (one_shot, False, True)]:
                        a, b = [page.evaluate("args=>gateProbe.pcm(args)", hit) for hit in hits]
                        self.assertGreater(a[0], .02, a)
                        self.assertGreater(b[0], .02, b)
                        self.assertEqual(a[3] > .02, first_tail, a)
                        self.assertEqual(b[1] > .02, second_tail, b)
                        self.assertLess(a[4], .0001, a)
                        self.assertLess(b[4], .0001, b)


                    # While running, the meter may only change a held step.
                    gate.click()
                    play = page.locator("#play")
                    play.click()
                    length(5).click()
                    expect(page.locator("#status")).to_have_text(
                        "Hold a step to set its gate during playback."
                    )
                    self.assertEqual(page.evaluate("gateProbe.snapshot().steps[0].gate"), 4)
                    step(1).focus()
                    page.keyboard.down("Space")
                    length(5).click()
                    page.keyboard.up("Space")
                    self.assertEqual(page.evaluate("gateProbe.snapshot().steps[0].gate"), 5)
                    play.click()

                    page.locator("#seqView").click()
                    pads = page.get_by_role("group", name="Stock Note keyboard").locator("[data-note-step]")
                    duplicate = page.get_by_role("button", name="Duplicate steps", exact=True)
                    duplicate.click()
                    pads.nth(0).click()
                    pads.nth(1).click()
                    duplicate.click()
                    self.assertEqual(page.evaluate("gateProbe.snapshot().steps[1].gate"), 5)
                    page.get_by_role("button", name="Clear next step", exact=True).click()
                    pads.nth(1).click()
                    self.assertNotIn("gate", page.evaluate("gateProbe.snapshot().steps[1]"))
            finally:
                server.shutdown()
                thread.join(timeout=2)
