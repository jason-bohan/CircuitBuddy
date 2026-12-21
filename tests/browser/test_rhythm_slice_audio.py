"""Stock Slice Note auditions exact regions without rewriting pattern steps."""
import os
import tempfile
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError

from test_rhythm_mixer_mute_audio import QuietServer
from test_song_simulator import backbeat, call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmSliceNote(unittest.TestCase):
    def test_stock_controls_and_exact_slice_pcm(self):
        from playwright.sync_api import expect, sync_playwright

        web=Path(__file__).resolve().parents[2]/"web"
        with ThreadingHTTPServer(("127.0.0.1",0),partial(QuietServer,directory=str(web))) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"],
                ) as browser:
                    page=browser.new_page()

                    def instrument(route):
                        response=route.fetch()
                        route.fulfill(response=response,body=response.text()+"""
                            tracks[2].macro[1]=64;tracks[2].macro[2]=7;render();
                            const hits=[],play=rig.drum.bind(rig);
                            rig.drum=(...a)=>{hits.push(a);return play(...a);};
                            window.sliceProbe={hits,steps:()=>steps,tracks:()=>tracks,async pcm(args,stock=true){
                              const rate=48000,frames=30723,c=new OfflineAudioContext(1,rate*.72,rate);
                              const probe=new rig.constructor({stockSampleTuning:()=>stock});
                              probe.ctx=c;probe.filter=c.createGain();probe.filter.connect(c.destination);
                              const sample=c.createBuffer(1,frames,rate),data=sample.getChannelData(0);
                              for(let i=0;i<frames;i++)data[i]=(.045+.018*Math.floor(i*16/frames))*Math.sin(i/rate*2*Math.PI*300);
                              probe.drums=Array(8).fill(sample);
                              let span;
                              const create=c.createBufferSource.bind(c);
                              c.createBufferSource=()=>{const s=create(),start=s.start.bind(s);
                                s.start=(...a)=>{span=a;start(...a);};return s;};
                              probe.drum(args[0],args[1],0,[64,64,7,64,0,0,127,0],args[4],args[5]);
                              const pcm=(await c.startRendering()).getChannelData(0);
                              const rms=[.007,.029,.071,.145,.170,.38,.61].map(t=>{
                                const part=pcm.subarray(t*rate,(t+.006)*rate);
                                return Math.sqrt(part.reduce((sum,x)=>sum+x*x,0)/part.length);
                              });
                              return {span:span.slice(1).map(t=>Math.round(t*rate)),rms};
                            }};
                        """)

                    page.route("**/lab.js",instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.get_by_role("button",name="Track 3",exact=True).click()
                    original=page.evaluate("sliceProbe.steps()")
                    sample=page.locator("#sampleKey")
                    note=page.locator("#seqView")
                    modes=page.get_by_role("group",name="Sample Playback Mode")
                    grid=page.get_by_role("group",name="Slice Note pads")

                    def open_modes():
                        if not modes.is_visible():
                            sample.click(modifiers=["Shift"])
                        expect(modes).to_be_visible()

                    def mode(name):
                        return modes.get_by_role("button",name=name,exact=True)

                    def slice_keys():
                        return grid.locator("button[data-slice]:not([disabled])")

                    def hit(i):
                        n=page.evaluate("sliceProbe.hits.length")
                        key=grid.get_by_role("button",name=f"Slice {i}",exact=True)
                        expect(key).to_have_attribute("data-pad",str(16+i))
                        key.press("Enter")
                        page.wait_for_function("n=>sliceProbe.hits.length===n+1",arg=n)
                        return page.evaluate("sliceProbe.hits.at(-1)")

                    open_modes()
                    expect(mode("Keyboard")).to_have_attribute("aria-pressed","true")
                    expect(mode("16 slices")).to_be_hidden()
                    expect(mode("Slice")).to_have_attribute("data-pad","32")
                    mode("Slice").click()
                    expect(mode("16 slices")).to_have_attribute("aria-pressed","true")
                    expect(mode("4 slices")).to_have_attribute("data-pad","22")
                    for count in [8,16,4]:
                        open_modes()
                        mode(f"{count} slices").click()
                        note.click()
                        expect(slice_keys()).to_have_count(count)
                    expect(grid.locator("[data-slice-step]:disabled")).to_have_count(16)
                    first,last=hit(1),hit(4)
                    self.assertEqual([first[4],last[4]],[2,2])
                    pcm=lambda a:page.evaluate("a=>sliceProbe.pcm(a)",a)
                    low,high=pcm(first),pcm(last)
                    self.assertEqual(low["span"],[0,7680])
                    self.assertEqual(high["span"],[23042,7681])
                    self.assertGreater(high["rms"][0],low["rms"][0]*4)
                    self.assertLess(high["rms"][5],.0001)

                    open_modes()
                    mode("Reverse").click()
                    note.click()
                    reversed_last=pcm(hit(4))
                    self.assertEqual(reversed_last["span"],[0,7681])
                    self.assertGreater(reversed_last["rms"][0],high["rms"][0]*1.15)
                    self.assertLess(reversed_last["rms"][5],.0001)
                    bypass=page.evaluate("a=>sliceProbe.pcm(a,false)",last)
                    self.assertNotEqual(bypass["span"],high["span"])
                    n=page.evaluate("sliceProbe.hits.length")
                    page.locator("#play").click()
                    page.wait_for_function("n=>sliceProbe.hits.slice(n).some(a=>a[4]===2)",arg=n)
                    page.locator("#play").click()
                    self.assertTrue(page.evaluate("n=>sliceProbe.hits.slice(n).every(a=>!a[5]?.slice)",n))
                    self.assertEqual(page.evaluate("sliceProbe.steps()"),original)

                    sample.click()
                    n=page.evaluate("sliceProbe.hits.length")
                    page.locator("#drumSound").select_option("3")
                    page.wait_for_function("n=>sliceProbe.hits.length===n+1",arg=n)
                    self.assertEqual(page.evaluate("sliceProbe.hits.at(-1)[3].slice(1,3)"),[0,127])
                    self.assertEqual(page.evaluate("sliceProbe.tracks()[2].macro.slice(1,3)"),[64,7])
                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    page.get_by_role("button",name="Track 2",exact=True).click()
                    open_modes()
                    expect(mode("Keyboard")).to_have_attribute("aria-pressed","true")
                    page.get_by_role("button",name="Track 3",exact=True).click()
                    note.click()
                    expect(slice_keys()).to_have_count(4)
                    note.click(modifiers=["Shift"])
                    expect(grid).to_be_visible()
                    expect(page.get_by_role("group",name="Expanded Note keyboard")).to_be_hidden()
                    open_modes()
                    mode("Keyboard").click()
                    expect(mode("4 slices")).to_be_hidden()
                    note.click(modifiers=["Shift"])
                    expect(page.get_by_role("group",name="Expanded Note keyboard")).to_be_visible()
                    self.assertEqual(page.evaluate("sliceProbe.steps()"),original)
            finally:
                server.shutdown()
                thread.join(timeout=2)


class SliceSnapshot(unittest.TestCase):
    def test_card_round_trip_rejects_invalid_slice_mode_and_count(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            pattern=backbeat()
            pattern["tracks"][2].update(sampleNoteMode="slice",sampleSliceCount=8)
            call(url,pattern)
            self.assertEqual(call(url)["pattern"],pattern)
            for field,value in [("sampleNoteMode","random"),("sampleSliceCount",12),("sampleSliceCount",True)]:
                broken=backbeat()
                broken["tracks"][2][field]=value
                with self.assertRaises(HTTPError) as invalid:
                    call(url,broken)
                self.assertEqual(invalid.exception.code,400)
            self.assertEqual(call(url)["pattern"],pattern)
