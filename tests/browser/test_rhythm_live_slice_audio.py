"""Record uneven slice markers with the stock pad gesture and render their PCM."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class LiveSlicePoints(unittest.TestCase):
    def test_audio_clock_points_restore_and_cancel_without_pattern_edits(self):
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
                            tracks[0].sampleNoteMode="slice";tracks[0].sampleSliceCount=4;
                            tracks[0].sampleSliceTrims={"0:4:1":[1000,110],"0:8:0":[40,80],"2:4:0":[90,180]};
                            tracks[1].sampleSliceTrims={"1:4:0":[70,170]};
                            function fixture(ctx){
                              const rate=ctx.sampleRate,b=ctx.createBuffer(1,rate*2,rate);
                              const data=b.getChannelData(0);
                              for(let i=0;i<data.length;i++){
                                const t=i/rate;
                                data[i]=(t<.3?.12:t<.85?.42:.75)*Math.sin(2*Math.PI*200*t);
                              }
                              return b;
                            }
                            window.liveSliceProbe={
                              trims:()=>tracks.map(t=>t.sampleSliceTrims), steps:()=>JSON.stringify(steps),
                              async ready(){
                                await enable();rig.drums[0]=fixture(rig.ctx);
                                const start=AudioBufferSourceNode.prototype.start;
                                AudioBufferSourceNode.prototype.start=function(...args){
                                  if(this.buffer===rig.drums[0]&&args.length===1)window.sliceStarted=args[0];
                                  return start.apply(this,args);
                                };
                              },
                              time:()=>rig.ctx.currentTime,
                              async audio(){
                                const rate=48000,ctx=new OfflineAudioContext(1,rate*2,rate);
                                const probe=new rig.constructor({stockSampleTuning:()=>true});
                                probe.ctx=ctx;probe.filter=ctx.createGain();probe.filter.connect(ctx.destination);
                                probe.drums=[fixture(ctx)];
                                const chosen=slicePlayback(tracks[0],0,{count:4,index:3});
                                probe.drum(0,127,0,[64,0,127,64,0,0,127,0],0,{slice:chosen});
                                const output=(await ctx.startRendering()).getChannelData(0);
                                return [.025,.42,.8].map(t=>Math.max(...output.slice(t*rate,(t+.02)*rate).map(Math.abs)));
                              }
                            };
                            render();
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.evaluate("liveSliceProbe.ready()")
                    steps = page.evaluate("liveSliceProbe.steps()")
                    note = page.locator("#seqView")
                    normal = page.get_by_role("group", name="Slice Note pads")
                    live = page.get_by_role("group", name="Live Slice Points")
                    note.click()
                    expect(normal).to_be_visible()
                    note.click(modifiers=["Shift"])
                    expect(live).to_be_visible()
                    expect(live.get_by_role("button", name="Slice 5", exact=True)).to_be_disabled()
                    live.get_by_role("button", name="Slice 1", exact=True).click()
                    page.wait_for_function("Number.isFinite(window.sliceStarted)")
                    page.wait_for_function("liveSliceProbe.time()-sliceStarted >= .52")
                    live.get_by_role("button", name="Slice 4", exact=True).click()
                    page.wait_for_function("liveSliceProbe.time()-sliceStarted >= 1.06")
                    live.get_by_role("button", name="Slice 3", exact=True).click()
                    expect(normal).to_be_visible(timeout=4500)
                    trims = page.evaluate("liveSliceProbe.trims()")
                    first, middle, last = [trims[0][f"0:4:{index}"] for index in (0, 3, 2)]
                    self.assertEqual(first[0], 0)
                    self.assertTrue(860 < middle[0] < 1340, middle)
                    self.assertTrue(1930 < last[0] < 2530, last)
                    self.assertEqual(first[1], middle[0])
                    self.assertEqual(sum(middle), last[0])
                    self.assertEqual(sum(last), 4096)
                    self.assertEqual(trims[0]["0:4:1"], [1000, 110])
                    self.assertEqual(trims[0]["0:8:0"], [40, 80])
                    self.assertEqual(trims[0]["2:4:0"], [90, 180])
                    self.assertEqual(trims[1], {"1:4:0":[70,170]})
                    self.assertEqual(page.evaluate("liveSliceProbe.steps()"), steps)
                    page.locator("#save").click()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    self.assertEqual(page.evaluate("liveSliceProbe.trims()"), trims)
                    early, late, past = page.evaluate("liveSliceProbe.audio()")
                    self.assertGreater(early, .01)
                    self.assertGreater(late, .01)
                    self.assertLess(past, 1e-6)

                    note.click()
                    note.click(modifiers=["Shift"])
                    live.get_by_role("button", name="Slice 2", exact=True).click()
                    expect(page.locator("#viewInfo")).to_contain_text("Tap another pad")
                    page.locator("#play").click()
                    expect(page.locator("#play")).to_have_accessible_name("Stop")
                    note.click(modifiers=["Shift"])
                    expect(live).not_to_be_visible()
                    expect(page.locator("#status")).to_contain_text("Stop the sequencer")
                    page.locator("#play").click()
                    self.assertEqual(page.evaluate("liveSliceProbe.trims()"), trims)
                    self.assertEqual(page.evaluate("liveSliceProbe.steps()"), steps)
            finally:
                server.shutdown()
                thread.join(timeout=2)
