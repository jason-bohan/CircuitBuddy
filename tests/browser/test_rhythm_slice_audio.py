"""Stock Slice Note auditions and sequences exact sample regions."""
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
                            window.sliceProbe={hits,flip:()=>{steps[128].sampleFlip=3;},seed:()=>{steps[129]={on:true,velocity:75,repeats:1,gate:2};},steps:()=>steps,tracks:()=>tracks,async pcm(args,stock=true){
                              const rate=48000,frames=args[0]===3?24579:30723,c=new OfflineAudioContext(1,rate*.72,rate);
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
                    expect(grid.locator("[data-slice-step]:not([disabled])")).to_have_count(16)
                    first,last=hit(1),hit(4)
                    self.assertEqual([first[4],last[4]],[2,2])
                    pcm=lambda a:page.evaluate("a=>sliceProbe.pcm(a)",a)
                    low,high=pcm(first),pcm(last)
                    self.assertEqual(low["span"],[0,7680])
                    self.assertEqual(high["span"],[23042,7681])
                    self.assertGreater(high["rms"][0],low["rms"][0]*4)
                    self.assertLess(high["rms"][5],.0001)

                    step=lambda i:grid.locator(f"[data-slice-step='{i-1}']")
                    page.evaluate("sliceProbe.seed()")
                    for column,choice in [(1,3),(2,1),(3,4)]:
                        key=grid.get_by_role("button",name=f"Slice {choice}",exact=True)
                        key.dispatch_event("pointerdown",{"pointerId":83,"button":0,"pointerType":"touch","pressure":.5})
                        step(column).click()
                        key.dispatch_event("pointerup",{"pointerId":83,"button":0,"pointerType":"touch"})
                    saved=page.evaluate("sliceProbe.steps()")
                    self.assertEqual((saved[129]["velocity"],saved[129]["gate"]),(75,2))
                    self.assertEqual(saved[64:128],original[64:128])
                    self.assertFalse(page.evaluate("Boolean(localStorage.getItem('circuitbuddy.pattern.v3'))"))
                    step(3).click()
                    expect(step(3)).to_have_attribute("aria-pressed","false")
                    step(3).click()
                    expect(step(3)).to_have_attribute("aria-pressed","true")

                    def check_order(reverse=False):
                        n=page.evaluate("sliceProbe.hits.length")
                        page.locator("#play").click()
                        page.wait_for_function("n=>sliceProbe.hits.slice(n).filter(a=>a[4]===2&&a[5]?.slice).length>=3",arg=n)
                        page.locator("#play").click()
                        hits=page.evaluate("n=>sliceProbe.hits.slice(n).filter(a=>a[4]===2&&a[5]?.slice).slice(0,3)",n)
                        self.assertEqual([a[5]["slice"]["index"] for a in hits],[2,0,3])
                        frames=24579 if hits[0][0]==3 else 30723
                        boundaries=[(i*frames//4,(i+1)*frames//4) for i in [2,0,3]]
                        self.assertEqual([pcm(a)["span"] for a in hits],
                                         [[frames-end if reverse else start,end-start]
                                          for start,end in boundaries])

                    check_order()
                    open_modes()
                    mode("8 slices").click()
                    note.click()
                    check_order()
                    open_modes()
                    mode("4 slices").click()
                    note.click()
                    programmed=page.evaluate("sliceProbe.steps()")
                    open_modes()
                    mode("Reverse").click()
                    note.click()
                    reversed_last=pcm(hit(4))
                    self.assertEqual(reversed_last["span"],[0,7681])
                    self.assertGreater(reversed_last["rms"][0],high["rms"][0]*1.15)
                    self.assertLess(reversed_last["rms"][5],.0001)
                    bypass=page.evaluate("a=>sliceProbe.pcm(a,false)",last)
                    self.assertNotEqual(bypass["span"],high["span"])
                    check_order(reverse=True)
                    self.assertEqual(page.evaluate("sliceProbe.steps()"),programmed)

                    # Trim only source 2, slice 3 of 4. Start/Length are not track trim.
                    hit(3)
                    start=page.get_by_role("slider",name="Slice Start",exact=True)
                    length=page.get_by_role("slider",name="Slice Length",exact=True)
                    expect(start).to_have_value("2048")
                    start.press("ArrowRight")
                    expect(start).to_have_value("2080")
                    start.press("Shift+ArrowLeft")
                    expect(start).to_have_value("2079")
                    length.press("Shift+ArrowLeft")
                    expect(length).to_have_value("1023")
                    window=lambda frames: [frames-(3102*frames//4096),
                                           3102*frames//4096-2079*frames//4096]
                    self.assertEqual(pcm(hit(3))["span"],window(30723))
                    self.assertEqual(pcm(hit(4))["span"],[0,7681])
                    self.assertEqual(page.evaluate("sliceProbe.tracks()[2].macro.slice(1,3)"),[64,7])

                    open_modes()
                    mode("8 slices").click()
                    note.click()
                    eighth=pcm(hit(3))
                    self.assertEqual(eighth["span"],[19202,3841])
                    open_modes()
                    mode("4 slices").click()
                    note.click()

                    # A different-length sample flip keeps its own equal division.
                    page.evaluate("sliceProbe.flip()")
                    before=page.evaluate("sliceProbe.hits.length")
                    page.locator("#play").click()
                    page.wait_for_function("n=>sliceProbe.hits.slice(n).some(a=>a[0]===3&&a[4]===2&&a[5]?.slice)",arg=before)
                    page.locator("#play").click()
                    flipped=page.evaluate("n=>sliceProbe.hits.slice(n).find(a=>a[0]===3&&a[4]===2&&a[5]?.slice)",before)
                    self.assertEqual(pcm(flipped)["span"],[6145,6145])
                    page.evaluate("delete sliceProbe.steps()[128].sampleFlip")
                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_have_text("Reloaded from this browser")
                    page.get_by_role("button",name="Track 3",exact=True).click()
                    note.click()
                    self.assertEqual(pcm(hit(3))["span"],window(30723))
                    self.assertEqual(pcm(hit(4))["span"],[0,7681])
                    before=page.evaluate("sliceProbe.hits.length")
                    page.locator("#play").click()
                    page.wait_for_function("n=>sliceProbe.hits.slice(n).some(a=>a[0]===2&&a[4]===2&&a[5]?.slice?.index===2)",arg=before)
                    page.locator("#play").click()
                    resumed=page.evaluate("n=>sliceProbe.hits.slice(n).find(a=>a[0]===2&&a[4]===2&&a[5]?.slice?.index===2)",before)
                    self.assertEqual(pcm(resumed)["span"],window(30723))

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
                    check_order(reverse=True)
                    note.click(modifiers=["Shift"])
                    expect(page.get_by_role("group",name="Live Slice Points")).to_be_visible()
                    expect(grid).to_be_hidden()
                    expect(page.get_by_role("group",name="Expanded Note keyboard")).to_be_hidden()
                    note.click(modifiers=["Shift"])
                    expect(grid).to_be_visible()
                    open_modes()
                    mode("Keyboard").click()
                    expect(mode("4 slices")).to_be_hidden()
                    note.click(modifiers=["Shift"])
                    expect(page.get_by_role("group",name="Expanded Note keyboard")).to_be_visible()
                    n=page.evaluate("sliceProbe.hits.length")
                    page.locator("#play").click()
                    page.wait_for_function("n=>sliceProbe.hits.slice(n).filter(a=>a[4]===2).length>=3",arg=n)
                    page.locator("#play").click()
                    self.assertTrue(page.evaluate("n=>sliceProbe.hits.slice(n).every(a=>!a[5]?.slice)",n))
                    self.assertEqual(page.evaluate("sliceProbe.steps()"),programmed)
            finally:
                server.shutdown()
                thread.join(timeout=2)


class SliceSnapshot(unittest.TestCase):
    def test_card_round_trip_rejects_invalid_slice_mode_and_count(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            pattern=backbeat()
            pattern["tracks"][2].update(sampleNoteMode="slice",sampleSliceCount=8)
            pattern["steps"][128]["sampleSlice"]={"index":3,"count":8}
            pattern["tracks"][2]["sampleSliceTrims"]={"2:4:2":[2079,1023]}
            call(url,pattern)
            self.assertEqual(call(url)["pattern"],pattern)
            for field,value in [("sampleNoteMode","random"),("sampleSliceCount",12),("sampleSliceCount",True)]:
                broken=backbeat()
                broken["tracks"][2][field]=value
                with self.assertRaises(HTTPError) as invalid:
                    call(url,broken)
                self.assertEqual(invalid.exception.code,400)
            self.assertEqual(call(url)["pattern"],pattern)

            for bad in [None, True, {"index":4,"count":4}, {"index":True,"count":8},
                        {"index":1,"count":12}, {"index":1,"count":4,"extra":0}]:
                broken=backbeat()
                broken["steps"][128]["sampleSlice"]=bad
                with self.assertRaises(HTTPError) as invalid:
                    call(url,broken)
                self.assertEqual(invalid.exception.code,400)
            self.assertEqual(call(url)["pattern"],pattern)

            for bad in [None, [], {"2:4:4":[0,1]}, {"2:4:2":[4000,1024]},
                        {"2:8:2":[0,0]}, {"8:4:2":[0,1]}, {"2:4:2":[True,14]}]:
                broken=backbeat()
                broken["tracks"][2]["sampleSliceTrims"]=bad
                with self.assertRaises(HTTPError) as invalid:
                    call(url,broken)
                self.assertEqual(invalid.exception.code,400)
            self.assertEqual(call(url)["pattern"],pattern)
