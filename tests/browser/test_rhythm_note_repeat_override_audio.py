"""Stock Note Repeat replaces only the held lane's scheduled attacks."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmNoteRepeatOverride(unittest.TestCase):
    def test_live_repeat_overrides_only_held_lane_without_recording(self):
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
                            steps=steps.map((_,i)=>({on:i<stride*2,velocity:i<stride?41:52,repeats:1,microSteps:63}));
                            $("tempo").value=240;render();
                            const hits=[], sources=new WeakMap();
                            const drum=rig.drum.bind(rig),cancel=rig.cancelDrum.bind(rig);
                            rig.drum=(...args)=>{
                              const src=drum(...args);
                              const hit={velocity:args[1],at:args[2],lane:args[4],cancelled:false};
                              hits.push(hit);sources.set(src,hit);
                              return src;
                            };
                            rig.cancelDrum=src=>{
                              sources.get(src).cancelled=true;
                              return cancel(src);
                            };
                            window.overrideProbe={hits,setup:()=>enable(),now:()=>rig.ctx.currentTime,
                              song:()=>JSON.stringify(steps),pressAfterQueue:()=>{
                                const at=rig.ctx.currentTime;
                                const future=hits.find(h=>h.lane===0&&h.velocity===41&&h.at>at+.045&&!h.cancelled);
                                if(!future)return null;
                                liveDrumPads[0].dispatchEvent(new PointerEvent("pointerdown",{
                                  pointerId:77,button:0,pointerType:"mouse",
                                }));
                                return future.at;
                              },
                              release:()=>liveDrumPads[0].dispatchEvent(new PointerEvent("pointerup",{pointerId:77}))};
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.evaluate("overrideProbe.setup()")
                    page.locator("#sampleRecKey").click(modifiers=["Shift"])
                    grid = page.get_by_role("group", name="Live Drum Pads")
                    expect(grid).to_be_visible()
                    grid.get_by_role("button", name="Latch repeat rate").click()
                    grid.get_by_role("button", name="1/8", exact=True).click()
                    song = page.evaluate("overrideProbe.song()")
                    page.locator("#play").click()
                    queued = page.wait_for_function("overrideProbe.pressAfterQueue()").json_value()
                    page.wait_for_function("overrideProbe.hits.filter(h=>h.lane===0&&h.velocity===127).length>=3")
                    held = page.evaluate("""at=>({
                        queued:overrideProbe.hits.find(h=>h.lane===0&&h.velocity===41&&h.at===at).cancelled,
                        own:overrideProbe.hits.filter(h=>h.lane===0&&h.velocity===41&&h.at>=at&&
                            h.at<overrideProbe.now()&&!h.cancelled).length,
                        other:overrideProbe.hits.filter(h=>h.lane===1&&h.velocity===52&&h.at>=at&&
                            h.at<overrideProbe.now()&&!h.cancelled).length,
                    })""", queued)
                    self.assertTrue(held["queued"], "the future step was already queued before the press")
                    self.assertEqual(held["own"], 0)
                    self.assertGreater(held["other"], 2)
                    at = page.evaluate("()=>{overrideProbe.release();return overrideProbe.now()}")
                    page.wait_for_function("""at=>overrideProbe.hits.some(h=>h.lane===0&&h.velocity===41&&
                        h.at>at&&!h.cancelled)""", arg=at)

                    # A quick release restores the exact attack already looked ahead.
                    ready = page.wait_for_function("""async ()=>{
                        const at=overrideProbe.pressAfterQueue();
                        if(at===null)return null;
                        await overrideProbe.setup();
                        const queued=overrideProbe.hits.find(h=>h.lane===0&&h.velocity===41&&h.at===at&&!h.cancelled);
                        const before=overrideProbe.now();
                        overrideProbe.release();
                        if(before>=at)return null;
                        return {suppressed:!queued,restored:overrideProbe.hits.some(h=>
                            h.lane===0&&h.velocity===41&&h.at===at&&!h.cancelled)};
                    }""").json_value()
                    self.assertEqual(ready, {"suppressed": True, "restored": True})
                    self.assertEqual(page.evaluate("overrideProbe.song()"), song)
            finally:
                server.shutdown()
                thread.join()
