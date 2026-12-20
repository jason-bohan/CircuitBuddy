"""Pattern order follows each lane's existing loop and switches at its boundary."""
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
class RhythmPatternOrder(unittest.TestCase):
    def test_direction_boundary_random_range_and_reopen(self):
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
                    page=browser.new_page()

                    def instrument(route):
                        response=route.fetch()
                        route.fulfill(response=response,body=response.text()+"""
                            steps=steps.map(()=>({on:false,velocity:96,repeats:1}));
                            for(let i=0;i<6;i++)steps[i]={on:true,velocity:30+i,repeats:1};
                            for(let i=0;i<16;i++)steps[stride+i]={on:true,velocity:60+i,repeats:1};
                            tracks[0].stockStart=1;tracks[0].stockEnd=4;
                            patternLength=16;$("tempo").value=120;render();
                            const hits=[],drum=rig.drum.bind(rig);
                            let queue=null;
                            rig.drum=(...args)=>{
                              if(clock!==null){
                                hits.push([nextTick,args[4],args[1]]);
                                if(args[4]===0&&queue?.tick===nextTick){
                                  const label=queue.label;queue=null;
                                  stockStepControls.find(p=>p.getAttribute("aria-label")===label)?.click();
                                }
                              }
                              return drum(...args);
                            };
                            window.orderProbe={hits,queue:(tick,label)=>{queue={tick,label};},
                               random:()=>{
                                 let i=0;const draws=[0,.999,.25,.5];
                                 Math.random=()=>draws[i++%draws.length];
                                 steps[2].on=false;
                               }};
                        """)

                    page.route("**/lab.js",instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    settings=page.locator("#patternSettingsKey")
                    settings.click()
                    grid=page.get_by_role("group",name="Pattern Settings",exact=True)
                    forward=grid.get_by_role("button",name="Forward",exact=True)
                    expect(forward).to_have_attribute("data-play-order","active")
                    reverse=grid.get_by_role("button",name="Reverse",exact=True)
                    ping=grid.get_by_role("button",name="Ping-pong",exact=True)
                    random=grid.get_by_role("button",name="Random",exact=True)
                    play=page.locator("#play")
                    page.evaluate("orderProbe.queue(1,'Reverse')")
                    play.click()
                    expect(reverse).to_have_attribute("data-play-order","queued")
                    expect(reverse).to_have_attribute("data-play-order","active")
                    page.wait_for_function("orderProbe.hits.some(([s])=>s>=7)")
                    hits=page.evaluate("orderProbe.hits.filter(([s])=>s<8)")
                    self.assertEqual([v for _,l,v in hits if l==0],[31,32,33,34,34,33,32,31])
                    self.assertEqual([v for _,l,v in hits if l==1],list(range(60,68)))
                    play.click()

                    ping.click()
                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    settings.click()
                    expect(ping).to_have_attribute("data-play-order","active")
                    play.click()
                    page.wait_for_function("orderProbe.hits.some(([s])=>s>=7)")
                    play.click()
                    self.assertEqual(page.evaluate("orderProbe.hits.filter(h=>h[0]<8&&h[1]===0).map(h=>h[2])"),
                                     [31,32,33,34,33,32,31,32])

                    random.click()
                    page.evaluate("orderProbe.hits.length=0;orderProbe.random()")
                    play.click()
                    page.wait_for_function("orderProbe.hits.some(([s])=>s>=3)")
                    play.click()
                    self.assertEqual(page.evaluate("orderProbe.hits.filter(h=>h[0]<4&&h[1]===0).map(h=>[h[0],h[2]])"),
                                     [[0,31],[1,34],[3,33]])
            finally:
                server.shutdown()
                thread.join(timeout=2)


class RhythmPatternOrderSnapshot(unittest.TestCase):
    def test_stock_order_round_trip_and_invalid_refusal(self):
        with TemporaryDirectory() as card,running(card) as url:
            pattern=backbeat()
            pattern["tracks"][0]["stockPlayOrder"]="ping-pong"
            call(url,pattern)
            self.assertEqual(call(url)["pattern"],pattern)
            pattern["tracks"][0]["stockPlayOrder"]="sideways"
            with self.assertRaises(HTTPError) as error:
                call(url,pattern)
            self.assertEqual(error.exception.code,400)
            self.assertEqual(call(url)["pattern"]["tracks"][0]["stockPlayOrder"],"ping-pong")
