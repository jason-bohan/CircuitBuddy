"""Stock Step Page changes a single lane without restarting the clock."""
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
class RhythmStepPage(unittest.TestCase):
    def test_shift_patterns_pins_stock_view_only_and_transport_keeps_both_pages(self):
        from playwright.sync_api import expect, sync_playwright
        web=Path(__file__).resolve().parents[2]/"web"
        with ThreadingHTTPServer(("127.0.0.1",0),partial(QuietServer,directory=str(web))) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw,pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,args=["--mute-audio"]
                ) as browser:
                    page=browser.new_page()
                    def instrument(route):
                        response=route.fetch()
                        route.fulfill(response=response,body=response.text()+"""
                            steps=steps.map(()=>({on:false,velocity:96,repeats:1}));
                            steps[0].on=true;
                            steps[stride]={on:true,velocity:45,repeats:1};
                            steps[stride+16]={on:true,velocity:105,repeats:1};
                            tracks[1].stockStepLength=32;patternLength=16;$("tempo").value=180;render();
                            const hits=[],drum=rig.drum.bind(rig);
                            rig.drum=(...args)=>{
                              if(clock!==null)hits.push({lane:args[4],velocity:args[1],at:args[2]});
                              return drum(...args);
                            };
                            window.viewLockProbe={hits,cursor:()=>laneCursor(1)};
                        """)
                    page.route("**/lab.js",instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.get_by_role("button",name="Track 2",exact=True).click()
                    page.locator("#gateKey").click()
                    key=page.locator("#pageSelect")
                    patterns=page.locator("#patternsKey")
                    shift=page.locator("#shiftKey")
                    play=page.locator("#play")
                    expect(key).to_have_attribute("data-step-page","one")
                    shift.hover();page.mouse.down()
                    expect(patterns).to_have_attribute("data-stock-view-lock","off")
                    page.mouse.up()
                    play.click()
                    expect(key).to_have_attribute("data-step-page","two",timeout=6000)
                    shift.hover();page.mouse.down()
                    try:
                        patterns.press("Enter")
                        expect(patterns).to_have_attribute("data-stock-view-lock","on")
                    finally:
                        page.mouse.up()
                    page.wait_for_function("viewLockProbe.cursor()>=0&&viewLockProbe.cursor()<16")
                    expect(key).to_have_attribute("data-step-page","two")
                    expect(page.get_by_role("button",name="Step 17",exact=True)).to_be_visible()
                    key.click()
                    expect(key).to_have_attribute("data-step-page","one")
                    page.wait_for_function("viewLockProbe.cursor()>=16")
                    expect(key).to_have_attribute("data-step-page","one")
                    page.locator("#velocityKey").click()
                    expect(key).to_have_attribute("data-step-page","one")
                    patterns.press("Shift+Enter")
                    expect(key).to_have_attribute("data-step-page","two",timeout=6000)
                    expect(play).to_have_attribute("aria-label","Stop")
                    hits=page.evaluate("viewLockProbe.hits.filter(h=>h.lane===1).slice(0,4)")
                    self.assertEqual([h["velocity"] for h in hits],[45,105,45,105])
                    for a,b in zip(hits,hits[1:]):
                        self.assertAlmostEqual(b["at"]-a["at"],16*15/180,delta=.06)
                    # Lock is a view preference, not a project edit. Explicit save
                    # must not persist it; reopening defaults to inactive.
                    patterns.press("Shift+Enter")
                    expect(patterns).to_have_attribute("aria-description","View Lock on")
                    play.click()
                    page.locator("#save").click()
                    saved=page.evaluate("JSON.parse(localStorage.getItem('circuitbuddy.pattern.v3'))")
                    self.assertNotIn("stockViewLock",saved)
                    page.reload()
                    expect(patterns).to_have_attribute("aria-description","View Lock off")
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_stock_shift_patterns_does_not_activate_the_custom_section_cue(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card,running(card) as url,sync_playwright() as pw:
            song=backbeat()
            call(url,song)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page=browser.new_page()
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 1")
                patterns=page.locator("#patternsKey")
                cue=page.locator("#cueStatus")
                expect(patterns).to_have_attribute("aria-description","View Lock off")
                page.locator("#play").click()
                patterns.press("Shift+Enter")
                expect(patterns).to_have_attribute("aria-description","View Lock on")
                expect(page.locator(".pad[data-cue-section]")).to_have_count(0)
                expect(cue).not_to_contain_text("Next:")
                # The ordinary custom cue overlay is still separately usable.
                patterns.hover();page.mouse.down()
                expect(page.locator(".pad[data-cue-section]")).to_have_count(2)
                page.mouse.up()
                expect(page.locator(".pad[data-cue-section]")).to_have_count(0)
                expect(patterns).to_have_attribute("aria-description","View Lock on")
                page.locator("#play").click()
                self.assertEqual(call(url)["revision"],1)

    def test_unlocked_page_follow_waits_until_held_keyboard_step_releases(self):
        from playwright.sync_api import expect, sync_playwright
        import song_simulator as sim
        with tempfile.TemporaryDirectory() as card,running(card) as url,sync_playwright() as pw:
            song=sim.new_backbeat();song["bpm"]=180
            song["tracks"][1]["stockStepLength"]=32
            call(url,song)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page=browser.new_page()
                def probe(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+
                        "\nwindow.stockPageCursor=()=>laneCursor(1);")
                page.route("**/lab.js",probe)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 1")
                page.locator("#bank button").nth(1).click()
                page.locator("#seqView").click()
                grid=page.get_by_role("group",name="Stock Note keyboard")
                step=grid.locator('[data-note-step="0"]')
                key=page.locator("#pageSelect")
                expect(key).to_have_attribute("data-step-page","one")
                page.locator("#play").click()
                page.wait_for_function("stockPageCursor()>=8&&stockPageCursor()<12")
                step.hover();page.mouse.down()
                try:
                    pinned=page.wait_for_function("""()=>{
                      const cursor=stockPageCursor();
                      return cursor>=16&&cursor<24?document.querySelector('#pageSelect').dataset.stepPage:null;
                    }""").json_value()
                    self.assertEqual(pinned,"one")
                finally:
                    page.mouse.up()
                expect(key).to_have_attribute("data-step-page","two")
                page.locator("#play").click()
                self.assertEqual(call(url)["pattern"],song)

    def test_mixed_lengths_and_nondestructive_clear(self):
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
                            steps[0].on=true;steps[stride].on=true;steps[stride].velocity=48;
                            patternLength=16;$("tempo").value=240;render();
                            const hits=[],drum=rig.drum.bind(rig);
                            rig.drum=(...args)=>{
                              if(clock!==null)hits.push([nextTick,args[4],args[1],args[2]]);
                              return drum(...args);
                            };
                            window.pageProbe={hits,secondPage:()=>steps[stride+16]};
                        """)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    key=page.locator("#pageSelect")
                    play=page.locator("#play")
                    page.get_by_role("button",name="Track 2",exact=True).click()
                    expect(key).to_have_attribute("data-step-page","short")
                    key.click()
                    expect(key).to_have_attribute("data-step-page","two")
                    expect(page.locator("#viewInfo")).to_contain_text("Steps 17–32")
                    page.get_by_role("group",name="Rhythm Sample pads").locator('[data-sample-step="17"]').click()
                    self.assertTrue(page.evaluate("pageProbe.secondPage().on"))
                    page.locator("#gateKey").click()
                    step17=page.get_by_role("button",name="Step 17",exact=True)
                    expect(step17).to_be_visible()
                    step17.click()
                    page.get_by_role("button",name="Gate 4 steps",exact=True).click()
                    self.assertEqual(page.evaluate("pageProbe.secondPage().gate"),4)

                    def heard(first,last):
                        return page.evaluate(
                            "([a,b])=>pageProbe.hits.filter(([step])=>step>=a&&step<=b)",
                            [first,last],
                        )

                    play.click()
                    page.wait_for_function("pageProbe.hits.some(([step])=>step===16)")
                    expect(key).to_have_attribute("data-step-page","two")
                    # Choosing the other page during playback is a View Lock
                    # gesture; the unlocked stock sequencer follows its cursor.
                    page.locator("#patternsKey").press("Shift+Enter")
                    expect(page.locator("#patternsKey")).to_have_attribute("aria-description","View Lock on")
                    key.click()
                    expect(key).to_have_attribute("data-step-page","one")
                    expect(play).to_have_attribute("aria-label","Stop")
                    expect(step17).to_have_count(0)
                    page.wait_for_function("pageProbe.hits.some(([step])=>step===32)")
                    hits=heard(0,32)
                    self.assertEqual([(step,lane) for step,lane,_,_ in hits],
                                     [(0,0),(0,1),(16,0),(16,1),(32,0),(32,1)])
                    self.assertAlmostEqual(hits[4][3]-hits[0][3],2,delta=.060)
                    self.assertEqual([h[2] for h in hits if h[1]==1],[48,96,48])
                    play.click()
                    page.locator("#patternsKey").press("Shift+Enter")
                    expect(page.locator("#patternsKey")).to_have_attribute("aria-description","View Lock off")

                    clear=page.locator("#clearKey")
                    clear.hover()
                    page.mouse.down()
                    key.press("Enter")
                    page.mouse.up()
                    expect(key).to_have_attribute("data-step-page","short")
                    self.assertEqual(page.evaluate("pageProbe.secondPage().gate"),4)
                    page.evaluate("pageProbe.hits.length=0")
                    play.click()
                    page.wait_for_function("pageProbe.hits.some(([step])=>step===16)")
                    self.assertEqual([(s,l) for s,l,*_ in heard(0,16)],[(0,0),(0,1),(16,0),(16,1)])
                    # After shortening, Track 2 uses step 1 at step 16, not its Gate-4 hit.
                    self.assertEqual([h[2] for h in heard(0,16) if h[1]==1],[48,48])
                    self.assertEqual(page.evaluate("pageProbe.secondPage().gate"),4)
                    play.click()
                    key.click()
                    expect(step17).to_be_visible()
                    page.locator("#save").click()
                    saved=page.evaluate("JSON.parse(localStorage.getItem('circuitbuddy.pattern.v3'))")
                    self.assertEqual(saved["tracks"][1]["stockStepLength"],32)
                    self.assertNotIn("stockStepLength",saved["tracks"][0])
                    page.reload()
                    page.locator("#load").click()
                    page.get_by_role("button",name="Track 2",exact=True).click()
                    expect(key).to_have_attribute("data-step-page","one")
                    key.click()
                    expect(key).to_have_attribute("data-step-page","two")
                    self.assertEqual(page.evaluate("pageProbe.secondPage().gate"),4)
            finally:
                server.shutdown()
                thread.join(timeout=2)


class StepPageSnapshot(unittest.TestCase):
    def test_card_round_trip_rejects_unsupported_track_lengths(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            pattern = backbeat()
            pattern["tracks"][1]["stockStepLength"] = 32
            pattern["steps"][64 + 16]["on"] = True
            call(url, pattern)
            self.assertEqual(call(url)["pattern"], pattern)
            pattern["tracks"][1]["stockStepLength"] = 24
            with self.assertRaises(HTTPError) as invalid:
                call(url, pattern)
            self.assertEqual(invalid.exception.code, 400)
            self.assertEqual(call(url)["pattern"]["tracks"][1]["stockStepLength"], 32)
