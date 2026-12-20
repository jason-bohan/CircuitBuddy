"""Pad 28 reverses the stock track without changing its sample window or gate."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmSampleReverse(unittest.TestCase):
    def test_live_and_sequenced_reverse_with_gate_loop_and_track_isolation(self):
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
                            steps[0].on=steps[stride].on=true;
                            tracks[1].sound=tracks[0].sound;patternLength=8;$("tempo").value=120;render();
                            const hits=[],drum=rig.drum.bind(rig);
                            rig.drum=(...args)=>{hits.push(args);return drum(...args);};
                            window.reverseProbe={
                              hits, settings:()=>[tracks[0].sampleReverse,tracks[1].sampleReverse],
                              gate(value){steps[0].gate=value;},
                              async pcm(args, macro=[64,0,127,64,0,0,127,0]){
                                const rate=48000,ctx=new OfflineAudioContext(1,rate,rate);
                                const probe=new rig.constructor({stockSampleTuning:()=>true});
                                probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);
                                const sample=ctx.createBuffer(1,rate*.32,rate),pcm=sample.getChannelData(0);
                                for(let i=0;i<pcm.length;i++)pcm[i]=(i<pcm.length/2?.07:.4)*Math.sin(2*Math.PI*180*i/rate);
                                probe.drums=Array(8).fill(sample);
                                probe.drum(args[0],args[1],0,macro,args[4],args[5]);
                                const data=(await ctx.startRendering()).getChannelData(0);
                                return [.045,.21,.38,.54].map(t=>{
                                  const seg=data.slice(t*rate,(t+.025)*rate);
                                  return Math.sqrt(seg.reduce((sum,x)=>sum+x*x,0)/seg.length);
                                });
                              }
                            };
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    modes = page.get_by_role("group", name="Sample Playback Mode")
                    sample = page.locator("#sampleKey")
                    reverse = modes.get_by_role("button", name="Reverse", exact=True)

                    def mode_view():
                        if not modes.is_visible():
                            sample.click(modifiers=["Shift"])
                        expect(modes).to_be_visible()

                    mode_view()
                    expect(reverse).to_have_attribute("data-pad", "28")
                    expect(reverse).to_have_attribute("aria-pressed", "false")
                    reverse.click()
                    expect(reverse).to_have_attribute("aria-pressed", "true")
                    page.get_by_role("button", name="Track 2", exact=True).click()
                    mode_view()
                    expect(reverse).to_have_attribute("aria-pressed", "false")
                    page.get_by_role("button", name="Track 1", exact=True).click()
                    mode_view()
                    expect(reverse).to_have_attribute("aria-pressed", "true")

                    page.locator("#save").click()
                    reverse.click()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    self.assertEqual(page.evaluate("reverseProbe.settings()"), [True, None])

                    page.locator("#sampleRecKey").click(modifiers=["Shift"])
                    live = page.get_by_role("group", name="Live Drum Pads")
                    for lane in (1, 2):
                        live.get_by_role("button", name=f"Play Track {lane}", exact=True).click()
                        page.wait_for_function("n=>reverseProbe.hits.length===n", arg=lane)
                    a, b = page.evaluate("reverseProbe.hits")
                    self.assertEqual([a[4], b[4]], [0, 1])
                    rev, fwd = [page.evaluate("x=>reverseProbe.pcm(x)", x) for x in (a, b)]
                    self.assertGreater(rev[0], rev[1] * 4)
                    self.assertGreater(fwd[1], fwd[0] * 4)
                    # The low-volume first half stays low even when that window is reversed.
                    trimmed = page.evaluate("x=>reverseProbe.pcm(x,[64,0,63,64,0,0,127,0])", a)
                    self.assertAlmostEqual(trimmed[0], fwd[0], delta=.002)
                    self.assertLess(trimmed[1], .001)

                    page.get_by_role("button", name="Track 1", exact=True).click()

                    def sequence(mode, gate):
                        mode_view()
                        modes.get_by_role("button", name=mode, exact=True).click()
                        page.evaluate("n=>{reverseProbe.gate(n);reverseProbe.hits.length=0;}", gate)
                        play = page.locator("#play")
                        play.click()
                        page.wait_for_function("reverseProbe.hits.length>=2")
                        play.click()
                        hit = page.evaluate("reverseProbe.hits.find(x=>x[4]===0)")
                        return page.evaluate("x=>reverseProbe.pcm(x)", hit)

                    one = sequence("One Shot", 1)
                    gated = sequence("Gated", 1)
                    looped = sequence("Loop", 4)
                    self.assertGreater(one[0], one[1] * 4)
                    self.assertGreater(one[1], .005)
                    self.assertAlmostEqual(gated[0], one[0], delta=.002)
                    self.assertLess(gated[1], .001)
                    self.assertAlmostEqual(looped[2], one[0], delta=.002)
                    self.assertLess(looped[3], .001)
            finally:
                server.shutdown()
                thread.join(timeout=2)
