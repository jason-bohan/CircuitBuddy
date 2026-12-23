"""The stock Note keyboards honor actual pad release in each sample mode."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm")
class LiveNoteGate(unittest.TestCase):
    def test_oneshot_survives_release(self):
        self.exercise("One Shot", False)

    def test_gated_stops_on_release(self):
        self.exercise("Gated", False)

    def test_loop_repeats_until_release(self):
        self.exercise("Loop", False)

    def test_expanded_loop_stops_when_leaving_view(self):
        self.exercise("Loop", True)

    def test_keyboard_loop_stops_on_escape_before_key_release(self):
        self.exercise("Loop", False, cancel_escape=True)

    def test_release_before_audio_is_ready_does_not_leave_a_loop(self):
        self.exercise("Loop", False, delayed_enable=True)

    def test_slice_gated_stops_before_chop_end(self):
        self.exercise("Gated", False, sliced=True)

    def test_reverse_slice_loop_repeats_only_the_chop(self):
        self.exercise("Loop", False, sliced=True)

    def test_slice_loop_cancels_on_track_switch(self):
        self.exercise("Loop", False, sliced=True, cancel_view=True)

    def test_manual_drum_gated_stops_on_release(self):
        self.exercise("Gated", False, drums=True)

    def test_manual_drum_loop_stops_on_release(self):
        self.exercise("Loop", False, drums=True)

    def test_manual_drum_loop_releases_when_repeat_takes_over(self):
        self.exercise("Loop", False, drums=True, repeat_transition=True)

    def exercise(self, mode, expanded, cancel_escape=False, delayed_enable=False, sliced=False, cancel_view=False,
                 drums=False, repeat_transition=False):
        from playwright.sync_api import expect, sync_playwright

        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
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
                          tracks[0].macro=[64,0,127,64,0,0,127,0];render();
                          const hits=[],drum=rig.drum.bind(rig);
                          rig.drum=(...args)=>{
                            const source=drum(...args),entry={source,start:rig.ctx.currentTime,ended:null};
                            source.addEventListener("ended",()=>{entry.ended=rig.ctx.currentTime;});
                            hits.push(entry);return source;
                          };
                          let meter,blockedEnable=null,unblock=null;
                          const realEnable=enable;
                          enable=async(...args)=>{if(blockedEnable)await blockedEnable;return realEnable(...args);};
                          window.liveGateProbe={
                            delayEnable(){blockedEnable=new Promise(resolve=>unblock=resolve);},
                            resumeEnable(){unblock?.();blockedEnable=null;unblock=null;},
                            async prepare(seconds){
                              await enable();
                              const c=rig.ctx,b=c.createBuffer(1,Math.round(seconds*c.sampleRate),c.sampleRate);
                              const pcm=b.getChannelData(0);
                              for(let i=0;i<pcm.length;i++)pcm[i]=.35*Math.sin(2*Math.PI*240*i/c.sampleRate);
                              rig.drums[tracks[0].sound]=b;
                              meter=c.createAnalyser();meter.fftSize=512;rig.output.connect(meter);
                            },
                            state:()=>({n:hits.length,loop:hits.at(-1)?.source.loop??false,
                              loopStart:hits.at(-1)?.source.loopStart??0,
                              loopEnd:hits.at(-1)?.source.loopEnd??0,
                              firstEnded:hits[0]?.ended??null,loops:hits.filter(h=>h.source.loop).length,
                              pending:hits.filter(h=>h.ended===null).length,
                              age:hits.length?rig.ctx.currentTime-hits.at(-1).start:0,
                              ended:hits.at(-1)?.ended??null,
                              rms:(()=>{if(!meter)return 0;const a=new Float32Array(meter.fftSize);
                                meter.getFloatTimeDomainData(a);return Math.sqrt(a.reduce((s,v)=>s+v*v,0)/a.length);})(),
                              steps:structuredClone(steps)})
                          };
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("#sampleKey").click(modifiers=["Shift"])
                    mode_grid = page.get_by_role("group", name="Sample Playback Mode")
                    mode_grid.get_by_role("button", name=mode, exact=True).click()
                    if sliced:
                        mode_grid.get_by_role("button", name="Slice", exact=True).click()
                        mode_grid.get_by_role("button", name="4 slices", exact=True).click()
                        if mode == "Loop":
                            mode_grid.get_by_role("button", name="Reverse", exact=True).click()
                    if drums:
                        page.locator("#sampleRecKey").click(modifiers=["Shift"])
                    else:
                        page.locator("#seqView").click(modifiers=["Shift"] if expanded else [])
                    name = ("Live Drum Pads" if drums else "Slice Note pads" if sliced else
                            "Expanded Note keyboard" if expanded else "Stock Note keyboard")
                    grid = page.get_by_role("group", name=name)
                    expect(grid).to_be_visible()
                    note = grid.get_by_role("button", name="Play Track 1" if drums else
                                            "Slice 2" if sliced else "Play C4", exact=True)
                    if repeat_transition:
                        grid.get_by_role("button", name="Latch repeat rate", exact=True).click()
                    original = page.evaluate("liveGateProbe.state().steps")
                    seconds = .18 if mode == "Loop" else 1.5
                    page.evaluate("seconds=>liveGateProbe.prepare(seconds)", seconds * (4 if sliced else 1))
                    if delayed_enable:
                        page.evaluate("liveGateProbe.delayEnable()")
                        note.hover()
                        page.mouse.down()
                        page.mouse.up()
                        page.evaluate("liveGateProbe.resumeEnable()")
                        page.wait_for_timeout(350)
                        self.assertEqual(page.evaluate("liveGateProbe.state().n"), 0)
                        self.assertEqual(page.evaluate("liveGateProbe.state().steps"), original)
                        # A subsequent genuine hold still sounds and releases.
                    if cancel_escape:
                        note.focus()
                        page.keyboard.down("Space")
                    else:
                        note.hover()
                        page.mouse.down()
                    page.wait_for_function("liveGateProbe.state().n===1 && liveGateProbe.state().rms>.01")
                    if mode == "Loop":
                        # Three complete natural sample lengths have passed but held audio remains.
                        page.wait_for_function("liveGateProbe.state().age>.55")
                        held = page.evaluate("liveGateProbe.state()")
                        self.assertTrue(held["loop"])
                        self.assertIsNone(held["ended"])
                        self.assertGreater(held["rms"], .01)
                        if sliced:
                            # Reverse Slice 2 (original second quarter) is the third quarter
                            # of the mirrored sample, not a loop of the entire source.
                            self.assertAlmostEqual(held["loopStart"], .36, places=3)
                            self.assertAlmostEqual(held["loopEnd"], .54, places=3)
                    if repeat_transition:
                        grid.get_by_role("button", name="1/16", exact=True).press("Enter")
                        page.wait_for_function("liveGateProbe.state().firstEnded!==null && liveGateProbe.state().n>=3")
                        self.assertEqual(page.evaluate("liveGateProbe.state().loops"), 1)
                    if expanded or cancel_view:
                        # Actual Track button navigation while the pointer is still held.
                        page.locator("#bank button").nth(1).press("Enter")
                        expect(page.get_by_role("group", name="Rhythm Sample pads")).to_be_visible()
                        # Prove cancellation without relying on the held pointer's later release.
                        page.wait_for_function("liveGateProbe.state().ended!==null", timeout=500)
                    if cancel_escape:
                        page.keyboard.press("Escape")
                        page.wait_for_function("liveGateProbe.state().ended!==null", timeout=500)
                        page.keyboard.up("Space")
                    else:
                        page.mouse.up()
                    if mode == "One Shot":
                        page.wait_for_function("liveGateProbe.state().age>.25")
                        after = page.evaluate("liveGateProbe.state()")
                        self.assertIsNone(after["ended"])
                        self.assertGreater(after["rms"], .01)
                        page.wait_for_function("liveGateProbe.state().ended!==null", timeout=3000)
                    else:
                        page.wait_for_function("liveGateProbe.state().pending===0", timeout=1000)
                        page.wait_for_function("liveGateProbe.state().rms<.0001", timeout=1000)
                    if repeat_transition:
                        count = page.evaluate("liveGateProbe.state().n")
                        page.wait_for_timeout(400)
                        self.assertEqual(page.evaluate("liveGateProbe.state().n"), count)
                    self.assertEqual(page.evaluate("liveGateProbe.state().steps"), original)
            finally:
                server.shutdown()
                worker.join(timeout=2)
