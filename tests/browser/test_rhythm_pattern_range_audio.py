"""Stock Pattern Settings changes playback bounds without deleting hits."""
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
class RhythmPatternRange(unittest.TestCase):
    def test_bounds_playback_and_save_reload(self):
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
                            [30,40,50,60,70].forEach((v,i)=>steps[i]={on:true,velocity:v,repeats:1});
                            steps[stride].on=true;steps[stride+4].on=true;
                            patternLength=16;$("tempo").value=240;render();
                            const hits=[],drum=rig.drum.bind(rig);
                            rig.drum=(...args)=>{
                              if(clock!==null)hits.push([nextTick,args[4],args[1]]);
                              return drum(...args);
                            };
                            window.rangeProbe={hits,steps:()=>steps.slice(0,5)};
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    settings = page.locator("#patternSettingsKey")
                    settings.click()
                    grid = page.get_by_role("group", name="Pattern Settings", exact=True)
                    expect(grid).to_be_visible()
                    step = lambda n: grid.get_by_role("button", name=f"Step {n}", exact=True)
                    expect(step(16)).to_have_attribute("data-pattern-bound", "end")
                    step(4).click()
                    expect(step(4)).to_have_attribute("data-pattern-bound", "end")
                    expect(step(5)).to_have_attribute("data-pattern-outside", "hit")
                    step(2).click(modifiers=["Shift"])
                    expect(page.locator("#viewInfo")).to_contain_text("Steps 2–4")
                    step(1).click()
                    expect(page.locator("#viewInfo")).to_contain_text("Steps 2–4")
                    original = page.evaluate("rangeProbe.steps()")

                    play = page.locator("#play")
                    play.click()
                    page.wait_for_function("rangeProbe.hits.some(([s])=>s===6)")
                    hits = page.evaluate("rangeProbe.hits.filter(([s])=>s<=6)")
                    self.assertEqual([(s,v) for s,l,v in hits if l==0],
                                     [(0,40),(1,50),(2,60),(3,40),(4,50),(5,60),(6,40)])
                    self.assertEqual([s for s,l,_ in hits if l==1], [0,4])
                    play.click()
                    self.assertEqual(page.evaluate("rangeProbe.steps()"), original)

                    page.locator("#save").click()
                    page.reload()
                    page.locator("#load").click()
                    settings.click()
                    expect(page.locator("#viewInfo")).to_contain_text("Steps 2–4")
                    key=page.locator("#pageSelect")
                    key.click()
                    expect(step(17)).to_be_visible()
                    step(20).click()
                    expect(page.locator("#viewInfo")).to_contain_text("Steps 2–20")
                    key.click()
                    step(1).click(modifiers=["Shift"])
                    expect(page.locator("#viewInfo")).to_contain_text("Steps 1–20")
                    self.assertEqual(page.evaluate("rangeProbe.steps()"), original)
                    play.click()
                    page.wait_for_function("rangeProbe.hits.some(([s,l])=>s===4&&l===0)")
                    self.assertEqual(page.evaluate("rangeProbe.hits.filter(h=>h[1]===0).map(h=>h[2])"),
                                     [30,40,50,60,70])
                    play.click()
                    settings.click(modifiers=["Shift"])
                    expect(page.get_by_role("group",name="Step Probability",exact=True)).to_be_visible()
                    settings.click()
                    expect(grid).to_be_visible()
            finally:
                server.shutdown()
                thread.join(timeout=2)


class RhythmPatternRangeSnapshot(unittest.TestCase):
    def test_card_validates_order_and_limits(self):
        with TemporaryDirectory() as card, running(card) as url:
            pattern=backbeat()
            pattern["tracks"][0].update(stockStart=1, stockEnd=8)
            call(url,pattern)
            self.assertEqual(call(url)["pattern"],pattern)
            for invalid in (0,32,True):
                pattern["tracks"][0]["stockEnd"]=invalid
                with self.assertRaises(HTTPError) as error:
                    call(url,pattern)
                self.assertEqual(error.exception.code,400)
            self.assertEqual(call(url)["pattern"]["tracks"][0]["stockEnd"],8)
