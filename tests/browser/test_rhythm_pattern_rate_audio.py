"""Stock sync rate runs only its selected lane at a different musical division."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError

from test_rhythm_mixer_mute_audio import QuietServer
from test_song_simulator import backbeat, call, running


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmPatternRate(unittest.TestCase):
    def test_fast_lane_queues_slow_rate_and_keeps_neighbor_clock(self):
        from playwright.sync_api import expect, sync_playwright

        web=Path(__file__).resolve().parents[2]/"web"
        with ThreadingHTTPServer(("127.0.0.1",0),partial(QuietServer,directory=str(web))) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw,pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                    args=["--mute-audio","--autoplay-policy=no-user-gesture-required"],
                ) as browser:
                    page=browser.new_page()

                    def instrument(route):
                        response=route.fetch()
                        route.fulfill(response=response,body=response.text()+"""
                            steps=steps.map(()=>({on:false,velocity:96,repeats:1}));
                            for(let i=0;i<16;i++)steps[i]={on:true,velocity:60+i,repeats:1};
                            for(let i=0;i<4;i++)steps[stride+i]={on:true,velocity:32+i,repeats:1};
                            tracks[1].stockEnd=3;tracks[1].stockPlayOrder="reverse";
                            patternLength=16;$("tempo").value=120;render();
                            const hits=[],drum=rig.drum.bind(rig);
                            let queue=false;
                            rig.drum=(...args)=>{
                              if(clock!==null){
                                hits.push([nextTick,args[4],args[1],args[2]]);
                                if(args[4]===1&&queue&&args[1]===34){
                                  queue=false;
                                  stockStepControls.find(p=>p.getAttribute("aria-label")==="1/4")?.click();
                                }
                              }
                              return drum(...args);
                            };
                            window.rateProbe={hits,queue:()=>{queue=true;}};
                        """)

                    page.route("**/lab.js",instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.get_by_role("button",name="Track 2",exact=True).click()
                    page.locator("#patternSettingsKey").click()
                    grid=page.get_by_role("group",name="Pattern Settings",exact=True)
                    rate=lambda value:grid.get_by_role("button",name=value,exact=True)
                    expect(rate("1/16")).to_have_attribute("data-sync-rate","active")
                    for direction in ("1/4","1/4T","1/8","1/8T","1/16","1/16T","1/32","1/32T"):
                        expect(rate(direction)).to_be_enabled()
                    rate("1/32").click()
                    expect(rate("1/32")).to_have_attribute("data-sync-rate","active")
                    page.evaluate("rateProbe.queue()")
                    play=page.locator("#play")
                    play.click()
                    expect(rate("1/4")).to_have_attribute("data-sync-rate","queued")
                    expect(rate("1/4")).to_have_attribute("data-sync-rate","active")
                    page.wait_for_function("rateProbe.hits.filter(h=>h[1]===1).length>=6")
                    play.click()
                    data=page.evaluate("rateProbe.hits")
                    hat=[h for h in data if h[1]==1][:6]
                    kick=[h for h in data if h[1]==0][:7]
                    self.assertEqual([h[2] for h in hat],[35,34,33,32,35,34])
                    for h,target in zip(hat,[0,.0625,.125,.1875,.25,.75]):
                        self.assertAlmostEqual(h[3]-hat[0][3],target,delta=.014)
                    self.assertEqual([h[2] for h in kick],list(range(60,67)))
                    for h,target in zip(kick,range(7)):
                        self.assertAlmostEqual(h[3]-kick[0][3],target*.125,delta=.014)
                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    page.get_by_role("button",name="Track 2",exact=True).click()
                    page.locator("#patternSettingsKey").click()
                    expect(rate("1/4")).to_have_attribute("data-sync-rate","active")
                    rates={"1/4":4, "1/4T":8/3, "1/8":2, "1/8T":4/3,
                           "1/16":1, "1/16T":2/3, "1/32":1/2, "1/32T":1/3}
                    for label,multiple in rates.items():
                        with self.subTest(rate=label):
                            rate(label).click()
                            page.evaluate("rateProbe.hits.length=0")
                            play.click()
                            page.wait_for_function("rateProbe.hits.filter(h=>h[1]===1).length>=2")
                            play.click()
                            first,second=page.evaluate("rateProbe.hits.filter(h=>h[1]===1).slice(0,2)")
                            self.assertAlmostEqual(second[3]-first[3],.125*multiple,delta=.012)
            finally:
                server.shutdown()
                thread.join(timeout=2)


class RhythmPatternRateSnapshot(unittest.TestCase):
    def test_saved_track_rate_validates(self):
        with TemporaryDirectory() as card,running(card) as url:
            pattern=backbeat()
            pattern["tracks"][1]["stockSyncRate"]=7
            call(url,pattern)
            self.assertEqual(call(url)["pattern"],pattern)
            pattern["tracks"][1]["stockSyncRate"]=8
            with self.assertRaises(HTTPError) as error:
                call(url,pattern)
            self.assertEqual(error.exception.code,400)
            self.assertEqual(call(url)["pattern"]["tracks"][1]["stockSyncRate"],7)
