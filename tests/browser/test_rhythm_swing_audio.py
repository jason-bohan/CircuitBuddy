"""Stock Tempo/Swing moves alternate hits without shifting the quarter-note click."""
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
class RhythmSwing(unittest.TestCase):
    def test_swing_early_and_late_keep_click_bpm_and_sample_start(self):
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
                        route.fulfill(response=response, body=response.text()+"""
                            steps=steps.map((_,i)=>({on:i<8,velocity:96,repeats:1}));
                            steps[stride+1]={on:true,velocity:54,repeats:1,microSteps:33};
                            tracks[0].macro[1]=21;patternLength=16;$("tempo").value=240;render();
                            const hits=[],clicks=[],drum=rig.drum.bind(rig),tick=stockMetronome.tick.bind(stockMetronome);
                            rig.drum=(...args)=>{
                              if(clock!==null)hits.push([nextTick,args[4],args[2],args[3][1]]);
                              return drum(...args);
                            };
                            stockMetronome.tick=(...args)=>{clicks.push(args[2]);return tick(...args);};
                            window.swingProbe={hits,clicks};
                        """)

                    page.route("**/lab.js",instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    tempo_key=page.locator("#tempoKey")
                    tempo_key.click()
                    swing=page.get_by_role("slider",name="Swing",exact=True)
                    expect(swing).to_have_value("50")
                    expect(swing.locator("..")).to_contain_text("2 Swing")
                    page.keyboard.down("Shift")
                    page.locator("#clearKey").click()
                    page.keyboard.up("Shift")
                    play=page.locator("#play")
                    for key,value in (("End",80),("Home",20),("ArrowRight",21)):
                        swing.press(key)
                        expect(swing).to_have_value(str(value))
                        page.evaluate("swingProbe.hits.length=swingProbe.clicks.length=0")
                        play.click()
                        page.wait_for_function("swingProbe.hits.some(([step,lane])=>step>=4&&lane===0)")
                        data=page.evaluate("swingProbe")
                        play.click()
                        kick=[h for h in data["hits"] if h[1]==0][:5]
                        start=kick[0][2]
                        self.assertEqual([h[3] for h in kick],[21]*5)
                        for i,hit in enumerate(kick):
                            offset=(value-50)/50 if i%2 else 0
                            self.assertAlmostEqual(hit[2]-start,(i+offset)*.0625,delta=.012)
                        self.assertAlmostEqual(data["clicks"][1]-data["clicks"][0],.25,delta=.012)
                        micro=[h[2] for h in data["hits"] if h[1]==1]
                        self.assertEqual(len(micro),2)
                        self.assertLess(micro[1],kick[2][2])
                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    tempo_key.click()
                    expect(swing).to_have_value("21")
                    page.locator("#newClearProject").click()
                    expect(swing).to_have_value("50")
                    page.locator("#undoClearLab").click()
                    expect(swing).to_have_value("21")
                    tempo_key.click()
                    expect(page.get_by_role("slider",name="Start",exact=True)).to_have_value("21")
            finally:
                server.shutdown()
                thread.join(timeout=2)


class RhythmSwingSnapshot(unittest.TestCase):
    def test_optional_project_swing_validates_and_round_trips(self):
        with TemporaryDirectory() as card, running(card) as url:
            pattern=backbeat()
            pattern["swing"]=80
            call(url,pattern)
            self.assertEqual(call(url)["pattern"],pattern)
            for invalid in (19,81,20.5,True):
                pattern["swing"]=invalid
                with self.assertRaises(HTTPError) as error:
                    call(url,pattern)
                self.assertEqual(error.exception.code,400)
            self.assertEqual(call(url)["pattern"]["swing"],80)
