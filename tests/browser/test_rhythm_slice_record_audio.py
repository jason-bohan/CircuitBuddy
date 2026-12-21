"""Play slices into the running stock lane and verify the saved audio."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmSliceRecord(unittest.TestCase):
    def test_live_slices_capture_the_lane_and_reopen(self):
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
                            Object.assign(tracks[2],{stockStepLength:16,stockStart:5,stockEnd:5,
                              sampleNoteMode:"slice",sampleSliceCount:4,
                              sampleSliceTrims:{[sliceTrimKey(2,4,2)]:[2304,768]}});
                            steps[133]={on:true,velocity:51,repeats:1,gate:2,probability:8};
                            const hits=[],drum=rig.drum.bind(rig);
                            rig.drum=(...args)=>{hits.push(args);return drum(...args);};
                            window.sliceRecProbe={hits,state:()=>steps.map(hit=>({...hit})),async heard(args){
                              const rate=48000,c=new OfflineAudioContext(1,12000,rate);
                              const probe=new rig.constructor({stockSampleTuning:()=>true});
                              probe.ctx=c;probe.filter=c.createGain();probe.filter.connect(c.destination);
                              const sample=c.createBuffer(1,48000,rate),data=sample.getChannelData(0);
                              for(let i=0;i<data.length;i++)
                                data[i]=.3*Math.sin(i/rate*2*Math.PI*(300+200*Math.floor(i/12000)));
                              probe.drums=Array(8).fill(sample);
                              probe.drum(args[0],args[1],0,args[3],args[4],args[5]);
                              const out=(await c.startRendering()).getChannelData(0).slice(480,5280);
                              let crossings=0;
                              for(let i=1;i<out.length;i++)if(out[i]>=0&&out[i-1]<0)crossings++;
                              return crossings*10;
                            }};
                            render();
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.get_by_role("button", name="Track 3", exact=True).click()
                    note, record, play = [page.locator(x) for x in ["#seqView", "#recordOrgan", "#play"]]
                    note.click()
                    grid = page.get_by_role("group", name="Slice Note pads")
                    original = page.evaluate("sliceRecProbe.state()")

                    def pad(n):
                        return grid.get_by_role("button", name=f"Slice {n}", exact=True)

                    def gesture(key, event, pressure=0.5):
                        key.dispatch_event(event, {"pointerId": 83, "button": 0, "pointerType": "touch", "pressure": pressure})

                    expect(record).to_have_accessible_name("Arm Slice Note recording")
                    record.click()
                    pad(2).press("Enter")
                    self.assertEqual(page.evaluate("sliceRecProbe.state()"), original)
                    play.click()
                    page.wait_for_function("sliceRecProbe.hits.some(a=>a[4]===2)")

                    gesture(pad(2), "pointerdown")
                    gesture(pad(2), "pointercancel")
                    self.assertEqual(page.evaluate("sliceRecProbe.state()"), original)

                    # A manual hold-slice/step edit must not also record on the playhead.
                    gesture(pad(4), "pointerdown")
                    grid.locator('[data-slice-step="1"]').click()
                    gesture(pad(4), "pointerup")
                    manual = page.evaluate("sliceRecProbe.state()")
                    self.assertEqual(manual[129]["sampleSlice"], {"index": 3, "count": 4})
                    self.assertEqual(manual[133], original[133])

                    gesture(pad(3), "pointerdown")
                    gesture(pad(3), "pointerup")
                    expect(grid.locator('[data-slice-step="5"]')).to_have_text("3")
                    changed = page.evaluate("sliceRecProbe.state()")
                    self.assertEqual(changed[133], {**original[133], "velocity": 64,
                                                    "sampleSlice": {"index": 2, "count": 4}})
                    self.assertEqual([i for i, x in enumerate(changed) if x != original[i]], [129, 133])
                    self.assertFalse(page.evaluate("Boolean(localStorage.getItem('circuitbuddy.pattern.v3'))"))
                    play.click()
                    expect(record).to_have_attribute("aria-pressed", "false")
                    play.click()
                    pad(1).press("Enter")
                    self.assertEqual(page.evaluate("sliceRecProbe.state()"), changed)
                    play.click()

                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    self.assertEqual(page.evaluate("sliceRecProbe.state()"), changed)
                    play.click()
                    page.wait_for_function("sliceRecProbe.hits.some(a=>a[4]===2&&a[5]?.slice?.index===2)")
                    play.click()
                    hit = page.evaluate("sliceRecProbe.hits.find(a=>a[4]===2&&a[5]?.slice?.index===2)")
                    self.assertEqual(hit[5]["slice"]["trim"], [2304, 768])
                    self.assertAlmostEqual(page.evaluate("a=>sliceRecProbe.heard(a)", hit), 700, delta=10)
            finally:
                server.shutdown()
                thread.join(timeout=2)
