import copy
import json
import os
import re
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import song_simulator as sim


@contextmanager
def running(card, **options):
    with sim.server_for(card, 0, **options) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def call(url, project=None):
    body = None if project is None else json.dumps(project).encode()
    req = Request(url + sim.API, data=body, headers={"Content-Type": "application/json"})
    with urlopen(req, timeout=5) as response:
        return json.load(response)


def backbeat():
    steps = [dict(on=False, velocity=94, repeats=1) for _ in range(512)]
    for i in (0, 8, 10, 64+4, 64+12):
        steps[i]["on"] = True
    return dict(version=3, bpm=100, patternLength=16, steps=steps,
                tracks=[dict(sound=i, color="#80d3ff", mute=False, macro=[64]*8) for i in range(8)],
                engine="Organ", organ=dict(stops=2, speed=19), gridEffect="", scan=82,
                master=72, filter=-7, arpMode=1, chorus=dict(on=True, mode=0, tone=90),
                organLoop=dict(length=32, notes=[dict(step=7, pitch=p, velocity=101, gate=g)
                                                for p, g in [(53, 4), (57, 8), (60, 11)]],
                              rotor={"12": 119}))


class SongCardTest(unittest.TestCase):
    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Opt-in Chromium song library")
    def test_open_song_across_packs(self):
        from playwright.sync_api import expect, sync_playwright

        title = "Night & Day #2"
        with tempfile.TemporaryDirectory() as card, sync_playwright() as pw:
            for pack, slot, name, tempo in (("00_Buddy", 1, "Buddy Backbeat", 100),
                                            ("02_Demos", 2, title, 119), ("07_Tape", 37, title, 132)):
                sim.project_store.save(Path(card, pack, name), dict(sim.new_backbeat(), bpm=tempo),
                                       dict(sim.IDENTITY, pack=pack, project=slot))
            with running(card) as url, pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
                page = browser.new_page(viewport={"width": 375, "height": 740})
                page.goto(url)
                expect(page.locator("#status")).to_contain_text("revision 1")
                page.locator("#tempo").fill("111")
                page.locator("#tempo").press("Tab")
                page.locator("#openSong").click()
                library = page.get_by_role("dialog", name="Open song")
                search = library.get_by_role("searchbox")
                expect(library.locator("[aria-current]")).to_contain_text("Buddy Backbeat")
                self.assertTrue(library.evaluate("d => d.scrollWidth <= d.clientWidth"))
                search.fill("absent")
                expect(library).to_contain_text("No matches")
                search.fill("night")
                expect(library.locator("#songList button")).to_have_count(2)
                search.press("Enter")
                expect(library).to_be_visible()
                search.press("ArrowDown")
                expect(library.locator("#songList button").first).to_be_focused()
                page.keyboard.press("ArrowUp")
                expect(search).to_be_focused()
                prompts = []
                def cancel(dialog):
                    prompts.append(dialog.message)
                    dialog.dismiss()
                page.once("dialog", cancel)
                library.get_by_role("button", name=re.compile("07_Tape")).click()
                self.assertIn("discard unsaved edits", prompts[0])
                expect(page.locator("#tempo")).to_have_value("111")
                page.once("dialog", lambda dialog: dialog.accept())
                search.fill("07_tape")
                search.press("Enter")
                expect(page.locator("#status")).to_contain_text("Loaded " + title)
                expect(page.locator("#tempo")).to_have_value("132")
                page.locator("#tempo").fill("144")
                page.locator("#save").click()
                expect(page.locator("#status")).to_contain_text("revision 2")
                for pack, slot, tempo in (("02_Demos", 2, 119), ("07_Tape", 37, 144)):
                    saved, _, _ = sim.project_store.load(Path(card, pack, title),
                                                         dict(sim.IDENTITY, pack=pack, project=slot))
                    self.assertEqual(saved["bpm"], tempo)

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Opt-in Chromium song library")
    def test_open_song_empty_and_failed_listing(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
                page = browser.new_page()
                page.goto(url + "/index.html")
                expect(page.locator("#openSong")).to_be_hidden()
                page.goto(url)
                page.route("**/api/simulator/packs", lambda route: route.fulfill(status=503), times=1)
                page.locator("#openSong").click()
                expect(page.locator("#songCount")).to_contain_text("Could not read")
                page.keyboard.press("Escape")
                page.locator("#openSong").click()
                expect(page.locator("#songCount")).to_contain_text("No songs yet")
                page.get_by_role("button", name="Close song library").click()
                expect(page.locator("#openSong")).to_be_focused()

                # Simulate an old response arriving even after cancellation.
                page.evaluate("""() => {
                    const original = window.fetch;
                    window.fetch = (path, options) => {
                        if (path !== "/api/simulator/packs") return original(path, options);
                        window.fetch = original;
                        return new Promise(resolve => {
                            window.finishOldList = () => resolve({ok:true, json:async () =>
                                [{pack:"00_Buddy", project:"Stale", slot:1}]});
                        });
                    };
                }""")
                page.locator("#openSong").click()
                expect(page.locator("#songCount")).to_contain_text("Reading")
                page.keyboard.press("Escape")
                page.locator("#openSong").click()
                expect(page.locator("#songCount")).to_contain_text("No songs yet")
                page.evaluate("finishOldList()")
                expect(page.locator("#songCount")).to_contain_text("No songs yet")
                expect(page.locator("#songList button")).to_have_count(0)

    def test_native_wts_saved_phrase_validates_and_preserves_legacy_edits(self):
        field="simNativeWts"
        notes=[[0,60,96,8,0],[0,63,112,24],[7,65,88,6,127]]
        with tempfile.TemporaryDirectory() as card, running(card,native_grid=True) as url:
            call(url,sim.new_backbeat())
            saved=call(url)
            p=copy.deepcopy(saved["pattern"])
            p[field]=notes
            call(url,{"revision":saved["revision"],"pattern":p})
            saved=call(url)
            self.assertEqual(saved["pattern"][field],notes)
            for bad in (None,[[0,60,96,0]],[[True,60,96,8]],[[0,60,96,8]]*2,
                        [[0,60,96,8,128]],[[0,60,96,8,-1]],[[0,60,96,8,True]],
                        [[0,pitch,96,8] for pitch in range(60,65)]):
                invalid=copy.deepcopy(saved["pattern"])
                invalid[field]=bad
                with self.assertRaises(HTTPError) as err:
                    call(url,{"revision":saved["revision"],"pattern":invalid})
                self.assertEqual(err.exception.code,400)
                self.assertEqual(call(url),saved)
            for muted in (False,True):
                invalid=copy.deepcopy(saved["pattern"])
                invalid["steps"][6*64+1].update(on=True,muted=muted)
                with self.assertRaises(HTTPError) as err:
                    call(url,{"revision":saved["revision"],"pattern":invalid})
                self.assertEqual(err.exception.code,400)
                self.assertEqual(call(url),saved)
            legacy=copy.deepcopy(saved["pattern"])
            legacy.pop(field)
            legacy["bpm"]=116
            call(url,legacy)
            saved=call(url)
            self.assertEqual(saved["pattern"][field],notes)
            conflict=copy.deepcopy(saved["pattern"])
            conflict.pop(field)
            conflict["steps"][6*64]["on"]=True
            with self.assertRaises(HTTPError) as err:
                call(url,{"revision":saved["revision"],"pattern":conflict})
            self.assertEqual(err.exception.code,409)
            self.assertEqual(call(url),saved)
            explicit=copy.deepcopy(saved["pattern"])
            explicit[field]=[]
            call(url,{"revision":saved["revision"],"pattern":explicit})
            self.assertEqual(call(url)["pattern"][field],[])
            with self.assertRaises(HTTPError) as err:
                call(url,{"revision":saved["revision"],"pattern":saved["pattern"]})
            self.assertEqual(err.exception.code,409)

    def test_native_kit_shape_locks_require_a_bounded_hit(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            call(url,sim.new_backbeat())
            saved=call(url)
            for field in ("buddyKitStart","buddyKitDrive","buddyKitCutoff"):
                for value,col in ((-1,0),(128,0),(True,0),(16,1)):
                    invalid=copy.deepcopy(saved["pattern"])
                    invalid["steps"][col][field]=value
                    with self.assertRaises(HTTPError) as err:
                        call(url,{"revision":saved["revision"],"pattern":invalid})
                    self.assertEqual(err.exception.code,400)
                    self.assertEqual(call(url),saved)
            valid=copy.deepcopy(saved["pattern"])
            valid["steps"][0]["buddyKitStart"]=0
            call(url,{"revision":saved["revision"],"pattern":valid})
            self.assertEqual(call(url)["pattern"]["steps"][0]["buddyKitStart"],0)

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"),
                         "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_native_empty_slot_never_reuses_previous_engine_keyboard(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card,running(card,native_grid=True) as url,sync_playwright() as pw:
            song=sim.new_backbeat()
            call(url,song)
            song["simNativeWts"]=[[0,65,84,5],[8,67,96,5]]
            call(url,{"revision":1,"pattern":song})
            saved=call(url)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page=browser.new_page(viewport={"width":1440,"height":1150})
                def observe(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
window.emptyTrace={live:[],wts:[],drums:[]};
const oldNote=AudioRig.prototype.note,oldDrum=AudioRig.prototype.drum;
AudioRig.prototype.note=function(id,pitch,velocity){
  const result=oldNote.call(this,id,pitch,velocity);
  if(this.voices.has(id))emptyTrace.live.push({id,pitch,velocity,engine:this.engine});
  return result;
};
AudioRig.prototype.drum=function(...args){const v=oldDrum.apply(this,args);if(v)emptyTrace.drums.push(args[4]);return v;};
""")
                def observe_wts(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
const oldStart=Jacquard.prototype.start;
Jacquard.prototype.start=function(note,velocity){if(window.emptyTrace)emptyTrace.wts.push([note,velocity]);return oldStart.call(this,note,velocity);};
""")
                def observe_lab(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+
                                  "\nwindow.emptyLive=()=>[...rig.voices.keys()];window.emptyScan=()=>scan;")
                page.route("**/audio.js",observe)
                page.route("**/jacquard.js",observe_wts)
                page.route("**/lab.js",observe_lab)
                page.goto(url+"/")
                native=page.locator("#nativeGrid")
                expect(native.locator("output").last).to_contain_text("Drum Kit")
                sample=native.get_by_role("button",name="Sample Sample Mode")
                sample.click()
                native.get_by_role("button",name="Number 2",exact=True).click()
                expect(native.locator("output").last).to_contain_text("Slot 2 · WTS")
                key=page.frame_locator("#fm").get_by_role("button",name="White key 8",exact=True)
                key.dispatch_event("keydown",{"key":"Enter"})
                page.wait_for_function("emptyTrace.live.some(n=>n.engine==='WTS')")
                native.get_by_role("button",name="Number 3",exact=True).click()
                expect(native.locator("output").last).to_contain_text("Slot 3 · Empty")
                before=page.evaluate("emptyTrace.live.length")
                pad=native.get_by_role("button",name="Row 2 pad 1",exact=True)
                pad.hover();page.mouse.down()
                page.wait_for_timeout(220);page.mouse.up()
                self.assertEqual(page.evaluate("emptyTrace.live.length"),before,
                                 "unassigned native slot must not play previous WTS")
                key.dispatch_event("keyup",{"key":"Enter"})
                self.assertEqual(page.evaluate("emptyLive()"),[])
                key.dispatch_event("keydown",{"key":"Enter"})
                page.wait_for_timeout(200)
                key.dispatch_event("keyup",{"key":"Enter"})
                self.assertEqual(page.evaluate("emptyTrace.live.length"),before,
                                 "FM-1 keyboard must not route an unassigned slot")
                expect(page.frame_locator("#fm").get_by_role("img",name="FM-1 instrument display")).to_contain_text("EMPTY SLOT 3")
                knob=page.frame_locator("#fm").get_by_label("Knob 2 (unavailable)",exact=True)
                expect(knob).to_have_attribute("aria-disabled","true")
                scan=page.evaluate("emptyScan()")
                knob.press("ArrowUp")
                self.assertEqual(page.evaluate("emptyScan()"),scan)
                native.get_by_role("button",name="Play",exact=True).click()
                page.wait_for_function("emptyTrace.wts.some(n=>n[0]===65&&n[1]===84)&&emptyTrace.wts.some(n=>n[0]===67&&n[1]===96)")
                self.assertEqual(page.evaluate("emptyTrace.live.length"),before)
                native.get_by_role("button",name="Stop",exact=True).click()
                native.get_by_role("button",name="Number 5",exact=True).click()
                expect(native.locator("output").last).to_contain_text("Slot 5 · Organ")
                pad.hover();page.mouse.down()
                try:
                    page.wait_for_function("emptyTrace.live.some(n=>n.engine==='Organ')")
                finally:
                    page.mouse.up()
                before=page.evaluate("emptyTrace.live.length")
                for slot in (4,6):
                    native.get_by_role("button",name=f"Number {slot}",exact=True).click()
                    expect(native.locator("output").last).to_contain_text(f"Slot {slot} · Empty")
                    expect(page.frame_locator("#fm").get_by_role("img",name="FM-1 instrument display")).to_contain_text(f"EMPTY SLOT {slot}")
                    pad.hover();page.mouse.down()
                    page.wait_for_timeout(200);page.mouse.up()
                    self.assertEqual(page.evaluate("emptyTrace.live.length"),before)
                native.get_by_role("button",name="Number 2",exact=True).click()
                expect(native.locator("output").last).to_contain_text("Slot 2 · WTS")
                expect(key).not_to_have_attribute("aria-disabled","true")
                key.dispatch_event("keydown",{"key":"Enter"})
                try:
                    page.wait_for_function("n=>emptyTrace.live.slice(n).some(v=>v.engine==='WTS')",arg=before)
                finally:
                    key.dispatch_event("keyup",{"key":"Enter"})
                page.reload()
                expect(native.locator("output").last).to_contain_text("Drum Kit")
                expect(page.frame_locator("#fm").get_by_role("img",name="FM-1 instrument display")).not_to_contain_text("EMPTY SLOT")
                self.assertEqual(call(url),saved)

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"),
                         "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_buddy_grid_mixer_release_keeps_track_controls_live(self):
        from playwright.sync_api import expect, sync_playwright
        from native_grid import IMAGE_SHA256

        def mixer_edge(value):
            def matches(response):
                request = response.request
                if request.method != "POST" or "/api/simulator/native-grid?" not in response.url:
                    return False
                d = request.post_data_json
                return (d.get("kind"), d.get("group"), d.get("index"), d.get("value")) == (
                    "panel", 2, 14, value)
            return matches

        song = sim.new_backbeat()
        with tempfile.TemporaryDirectory() as card, sync_playwright() as pw:
            folder = Path(card, "00_Buddy", "Buddy Backbeat")
            sim.project_store.save(folder, song, sim.IDENTITY)
            with sim.server_for(card, 0, native_grid=True) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
                        page = browser.new_page()
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        native = page.locator("#nativeGrid")
                        expect(native).to_have_attribute("data-image", IMAGE_SHA256)
                        mixer = native.get_by_role("button", name=re.compile(r"^Mixer\b"))
                        panel = page.get_by_role("dialog", name="Buddy Mixer")
                        mixer.hover()
                        with page.expect_response(mixer_edge(1)) as press:
                            page.mouse.down()
                        self.assertEqual(press.value.status, 200, press.value.text())
                        self.assertNotIn(0x015faf, press.value.json()["midi"])
                        expect(panel).not_to_be_visible()
                        with page.expect_response(mixer_edge(0)) as release:
                            page.mouse.up()
                        self.assertEqual(release.value.status, 200, release.value.text())
                        self.assertIn(0x015faf, release.value.json()["midi"])
                        expect(panel).to_be_visible()
                        panel.get_by_role("button", name="Back to editor").click()
                        native.get_by_role("button", name="Sample Sample Mode").click()
                        native.get_by_role("button", name="Number 2", exact=True).click()
                        expect(native.locator("output").last).to_contain_text("Slot 2 · WTS")
                        self.assertEqual(sim.project_store.load(folder, sim.IDENTITY)[0], song)
                finally:
                    server.shutdown()
                    thread.join()

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"),
                         "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_buddy_grid_length_browser_detent_targets_only_held_roll_pitch(self):
        from native_grid import IMAGE_SHA256
        from playwright.sync_api import expect, sync_playwright

        def edge(group, index, value=None):
            def matches(response):
                request = response.request
                if request.method != "POST" or "/api/simulator/native-grid?" not in response.url:
                    return False
                data = request.post_data_json
                return (data.get("kind"), data.get("group"), data.get("index")) == ("panel", group, index) and (
                    value is None or data.get("value") == value)
            return matches

        song = sim.new_backbeat()
        with tempfile.TemporaryDirectory() as card, sync_playwright() as pw:
            folder = Path(card, "00_Buddy", "Buddy Backbeat")
            sim.project_store.save(folder, song, sim.IDENTITY)
            with sim.server_for(card, 0, native_grid=True) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
                        page = browser.new_page(viewport={"width":1440, "height":1150})
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        native = page.locator("#nativeGrid")
                        expect(native).to_have_attribute("data-image", IMAGE_SHA256)
                        sample = native.get_by_role("button", name="Sample Sample Mode")
                        two = native.get_by_role("button", name="Number 2", exact=True)
                        length = native.locator(".macros .dial:not(.global-knob) input").nth(3)
                        expect(length).to_be_disabled()
                        sample.hover()
                        with page.expect_response(edge(2, 8, 1)):
                            page.mouse.down()
                        with page.expect_response(edge(2, 1, 1)) as selected:
                            two.press("Enter")
                        self.assertIn(0x0977af, selected.value.json()["midi"])
                        with page.expect_response(edge(2, 8, 0)):
                            page.mouse.up()
                        expect(native.locator("output").last).to_contain_text("Slot 2 · WTS")
                        expect(length).to_be_disabled()  # no held onset
                        c4 = native.get_by_role("button", name="Row 4 pad 1", exact=True)
                        d4 = native.get_by_role("button", name="Row 2 pad 1", exact=True)
                        for pad, index, pitch in ((c4,24,60),(d4,8,62)):
                            with page.expect_response(edge(1,index,0)) as added:
                                pad.click()
                            self.assertIn(0xab | (pitch << 8) | (1 << 16), added.value.json()["midi"])
                        before = added.value.json()["pads"]
                        self.assertEqual(before[8],before[24])
                        self.assertEqual(before[9],before[25])
                        self.assertNotEqual(before[8],before[9])
                        d4.hover()
                        with page.expect_response(edge(1,8)):
                            page.mouse.down()
                        expect(length).to_be_enabled()
                        expect(length).to_have_attribute("aria-label","Length")
                        with page.expect_response(edge(5,3,16)) as changed:
                            length.press("End")
                        state = changed.value.json()
                        self.assertEqual([n for n in state["midi"] if n & 255 in (0xaa,0xa8)],
                                         [0x013eaa,0x503ea8])
                        with page.expect_response(edge(1,8,0)) as released:
                            page.mouse.up()
                        after = released.value.json()["pads"]
                        self.assertNotEqual(after[9],before[9])
                        self.assertEqual(after[24:26],before[24:26])
                        d_tail = native.get_by_role("button", name="Row 2 pad 2", exact=True)
                        expect(d_tail).to_have_css("background-color","rgb("+", ".join(map(str,after[9]))+")")
                        expect(length).to_be_disabled()
                        # Hold the same pad with a keyboard while dragging the physical
                        # knob with a pointer: the reverse detent restores only D4.
                        d4.focus()
                        with page.expect_response(edge(1,8)):
                            page.keyboard.down("Space")
                        expect(length).to_be_enabled()
                        knob = native.locator(".macros .dial:not(.global-knob)").nth(3).locator("i")
                        knob.hover()
                        box = knob.bounding_box()
                        x,y = box["x"]+box["width"]/2, box["y"]+box["height"]/2
                        page.mouse.down()
                        with page.expect_response(edge(5,3,-16)) as shortened:
                            page.mouse.move(x,y+16)
                        self.assertEqual([n for n in shortened.value.json()["midi"] if n & 255 in (0xaa,0xa8)],
                                         [0x013eaa,0x303ea8])
                        page.mouse.up()
                        with page.expect_response(edge(1,8,0)) as restored:
                            page.keyboard.up("Space")
                        restored_pixels = restored.value.json()["pads"]
                        self.assertEqual(restored_pixels[9],before[9])
                        self.assertEqual(restored_pixels[24:26],before[24:26])
                        expect(length).to_be_disabled()
                        with page.expect_response(edge(2,8,0)):
                            sample.click()
                        d4.hover()
                        with page.expect_response(edge(1,8)):
                            page.mouse.down()
                        expect(length).to_be_disabled()
                        attempts = []
                        page.on("request",lambda request: attempts.append(request.post_data_json)
                                if request.method=="POST" and "/api/simulator/native-grid?" in request.url else None)
                        length.evaluate("(input)=>{input.value=80;input.dispatchEvent(new Event('input'));}")
                        page.wait_for_timeout(150)
                        self.assertFalse(any(d.get("kind")=="panel" and d.get("group")==5 and d.get("index")==3
                                             for d in attempts))
                        page.mouse.up()
                        self.assertFalse(released.value.json()["running"])
                        self.assertEqual(sim.project_store.load(folder, sim.IDENTITY)[0],song)
                finally:
                    server.shutdown()
                    thread.join()

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"),
                         "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_buddy_grid_pitch_and_velocity_target_held_wts_note(self):
        from native_grid import IMAGE_SHA256
        from playwright.sync_api import expect, sync_playwright

        def edge(group, index, value=None):
            def matches(response):
                request = response.request
                if request.method != "POST" or "/api/simulator/native-grid?" not in response.url:
                    return False
                data = request.post_data_json
                return (data.get("kind"), data.get("group"), data.get("index")) == ("panel", group, index) and (
                    value is None or data.get("value") == value)
            return matches

        song = sim.new_backbeat()
        with tempfile.TemporaryDirectory() as card, sync_playwright() as pw:
            folder = Path(card, "00_Buddy", "Buddy Backbeat")
            sim.project_store.save(folder, song, sim.IDENTITY)
            with sim.server_for(card, 0, native_grid=True) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
                        page = browser.new_page(viewport={"width":1440, "height":1150})
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        native = page.locator("#nativeGrid")
                        expect(native).to_have_attribute("data-image", IMAGE_SHA256)
                        sample = native.get_by_role("button", name="Sample Sample Mode")
                        two = native.get_by_role("button", name="Number 2", exact=True)
                        macros = native.locator(".macros .dial:not(.global-knob)")
                        pitch_input = macros.nth(0).locator("input")
                        velocity = macros.nth(1).locator("input")
                        expect(pitch_input).to_be_disabled()
                        sample.hover()
                        with page.expect_response(edge(2, 8, 1)):
                            page.mouse.down()
                        with page.expect_response(edge(2, 1, 1)) as selected:
                            two.press("Enter")
                        self.assertIn(0x0977af, selected.value.json()["midi"])
                        with page.expect_response(edge(2, 8, 0)):
                            page.mouse.up()
                        expect(native.locator("output").last).to_contain_text("Slot 2 · WTS")
                        expect(pitch_input).to_be_disabled()
                        expect(velocity).to_be_disabled()
                        for row, index in ((4,24),(2,8)):
                            with page.expect_response(edge(1,index,0)) as added:
                                native.get_by_role("button",name=f"Row {row} pad 1",exact=True).click()
                        before = added.value.json()["pads"]
                        d4 = native.get_by_role("button", name="Row 2 pad 1", exact=True)
                        d4.hover()
                        with page.expect_response(edge(1,8)):
                            page.mouse.down()
                        expect(pitch_input).to_be_enabled()
                        expect(pitch_input).to_have_attribute("aria-label","Pitch")
                        expect(velocity).to_be_enabled()
                        expect(velocity).to_have_attribute("aria-label","Velocity")
                        with page.expect_response(edge(5,0,1)) as changed:
                            pitch_input.press("ArrowUp")
                        self.assertEqual([n for n in changed.value.json()["midi"] if n & 255 in (0xaa,0xa6)],
                                         [0x013eaa,0x413ea6])
                        with page.expect_response(edge(5,1,16)) as louder:
                            velocity.press("End")
                        self.assertEqual([n for n in louder.value.json()["midi"] if n & 255 in (0xaa,0xa7)],
                                         [0x013faa,0x503fa7])
                        with page.expect_response(edge(1,8,0)) as released:
                            page.mouse.up()
                        after = released.value.json()["pads"]
                        self.assertNotEqual(after[0],before[0])
                        self.assertNotEqual(after[8],before[8])
                        self.assertEqual(after[24:26],before[24:26])
                        expect(pitch_input).to_be_disabled()
                        expect(velocity).to_be_disabled()
                        # Physical Macro 2 pointer turn, now against the moved note.
                        moved_pad = native.get_by_role("button", name="Row 1 pad 1", exact=True)
                        moved_pad.focus()
                        with page.expect_response(edge(1,0)):
                            page.keyboard.down("Space")
                        expect(velocity).to_be_enabled()
                        knob = macros.nth(1).locator("i")
                        knob.hover()
                        box = knob.bounding_box()
                        x,y = box["x"]+box["width"]/2, box["y"]+box["height"]/2
                        page.mouse.down()
                        with page.expect_response(edge(5,1,-16)) as quieter:
                            page.mouse.move(x,y+16)
                        self.assertEqual([n for n in quieter.value.json()["midi"] if n & 255 in (0xaa,0xa7)],
                                         [0x013faa,0x303fa7])
                        page.mouse.up()
                        with page.expect_response(edge(1,0,0)):
                            page.keyboard.up("Space")
                        with page.expect_response(edge(2,8,0)):
                            sample.click()
                        expect(pitch_input).to_be_disabled()
                        expect(velocity).to_have_attribute("aria-label","Start")
                        attempts = []
                        page.on("request",lambda request: attempts.append(request.post_data_json)
                                if request.method=="POST" and "/api/simulator/native-grid?" in request.url else None)
                        pitch_input.evaluate("(input)=>{input.value=80;input.dispatchEvent(new Event('input'));}")
                        page.wait_for_timeout(150)
                        self.assertFalse(any(d.get("kind")=="panel" and d.get("group")==5 and d.get("index")==0
                                             for d in attempts))
                        self.assertEqual(sim.project_store.load(folder, sim.IDENTITY)[0],song)
                finally:
                    server.shutdown()
                    thread.join()

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"),
                         "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_native_wts_scan_lock_uses_confirmed_guest_note(self):
        from playwright.sync_api import expect, sync_playwright

        song = sim.new_backbeat()
        with tempfile.TemporaryDirectory() as card, running(card,native_grid=True) as url, sync_playwright() as pw:
            call(url,song)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page(viewport={"width":1440,"height":1150})
                def trace(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
window.nativeScanTrace=[];
const priorScanStart=Jacquard.prototype.start;
Jacquard.prototype.start=function(pitch,velocity,scan){
  nativeScanTrace.push({pitch,scan:scan??null});
  return priorScanStart.call(this,pitch,velocity,scan);
};
""")
                page.route("**/jacquard.js",trace)
                page.goto(url+"/")
                native=page.locator("#nativeGrid")
                fm=page.frame_locator("#fm")
                expect(native.locator("output").last).to_contain_text("Drum Kit")
                page.locator("#fm").content_frame.locator("body").evaluate(
                    """()=>window.addEventListener("message",e=>{
                       if(e.source===parent&&e.data?.nativeWtsScan)window.confirmedScan=e.data.nativeWtsScan;
                    })""")
                native.get_by_role("button",name="Sample Sample Mode").hover()
                page.mouse.down()
                native.get_by_role("button",name="Number 2",exact=True).press("Enter")
                page.mouse.up()
                expect(native.locator("output").last).to_contain_text("Slot 2 · WTS")
                c4=native.get_by_role("button",name="Row 4 pad 1",exact=True)
                d4=native.get_by_role("button",name="Row 2 pad 1",exact=True)
                c4.click();d4.click()
                c4.hover();page.mouse.down()
                knob=fm.get_by_label("K3 Scan lock",exact=True)
                expect(knob).to_be_visible(timeout=3000)
                knob.press("ArrowUp")
                expect(fm.get_by_role("img",name="FM-1 instrument display")).to_contain_text("SCAN LOCK")
                old_token=page.locator("#fm").content_frame.locator("body").evaluate("()=>confirmedScan.token")
                page.mouse.up()
                expect(knob).to_have_count(0)
                native.get_by_role("button",name="Setup Save",exact=True).click()
                expect(native.locator("output").last).to_contain_text("Saved Buddy Backbeat")
                saved=call(url)["pattern"]
                self.assertEqual(saved["simNativeWts"],[[0,60,96,5,saved["scan"]+1],[0,62,96,5]])
                self.assertEqual(saved["scan"],48)
                native.get_by_role("button",name="Reload Buddy Backbeat",exact=True).click()
                expect(native.locator("output").last).to_contain_text("Drum Kit")
                expect(page.locator("#nativeWtsStatus")).to_contain_text("2 notes (saved to simulated card)")
                native.get_by_role("button",name="Play",exact=True).click()
                page.wait_for_function("nativeScanTrace.length>=2")
                self.assertEqual(page.evaluate("nativeScanTrace.slice(0,2)"),
                                 [{"pitch":60,"scan":49},{"pitch":62,"scan":None}])
                native.get_by_role("button",name="Stop",exact=True).click()
                native.get_by_role("button",name="Sample Sample Mode").hover()
                page.mouse.down()
                native.get_by_role("button",name="Number 2",exact=True).press("Enter")
                page.mouse.up()
                expect(native.locator("output").last).to_contain_text("Slot 2 · WTS")
                c4.hover();page.mouse.down()
                expect(knob).to_be_visible()
                display=fm.get_by_role("img",name="FM-1 instrument display")
                expect(display).to_contain_text("SCAN LOCK")
                expect(display).to_contain_text("49")
                # A delayed turn from the previous project generation must
                # not edit the same pitch once a new guest has reloaded.
                frame=page.locator("#fm").content_frame.locator("body")
                self.assertNotEqual(frame.evaluate("()=>confirmedScan.token"),old_token)
                frame.evaluate("""(_,token)=>parent.postMessage({
                  app:"CircuitBuddy",type:"nativeWtsScan",token,d:64
                },location.origin)""",old_token)
                page.wait_for_timeout(100)
                expect(display).to_contain_text("49")
                fm.get_by_role("button",name="SEL",exact=True).press("Enter")
                expect(display).to_contain_text("SCAN · BASE")
                page.mouse.up()
                expect(knob).to_have_count(0)
                native.get_by_role("button",name="Setup Save",exact=True).click()
                expect(native.locator("output").last).to_contain_text("Saved Buddy Backbeat")
                self.assertEqual(call(url)["pattern"]["simNativeWts"],[[0,60,96,5],[0,62,96,5]])
                # Render the actual Jacquard graph in Chromium. Locked and
                # unlocked notes retain separate waveforms even when the
                # shared Scan moves. Compare PCM, not just control state.
                metrics=page.evaluate("""async()=>{
                    const {Jacquard}=await import("/jacquard.js");
                    async function render(base,locked,notes,sweep){
                      const c=new OfflineAudioContext(1,8192,48000);
                      const synth=new Jacquard(c,[{output:c.destination,detune:0}],base);
                      for(const [pitch,lock] of notes)synth.start(pitch,96,lock?locked:undefined);
                      if(sweep!==undefined)synth.setScan(sweep);
                      const result=await c.startRendering();
                      return Array.from(result.getChannelData(0).slice(4096));
                    }
                    const locked=await render(0,127,[[60,true]]);
                    const expected=await render(127,127,[[60,false]]);
                    const base=await render(0,127,[[60,false]]);
                    const sibling=await render(0,127,[[62,false]]);
                    const chord=await render(0,127,[[60,true],[62,false]]);
                    const swept=await render(127,127,[[60,true],[62,false]],0);
                    const rms=(a,b)=>Math.sqrt(a.reduce((sum,x,i)=>sum+(x-b[i])**2,0)/a.length);
                    return {locked:rms(locked,expected),different:rms(locked,base),
                            chord:rms(chord,locked.map((x,i)=>x+sibling[i])),swept:rms(swept,chord)};
                }""")
                self.assertLess(metrics["locked"],1e-5,metrics)
                self.assertGreater(metrics["different"],.01,metrics)
                self.assertLess(metrics["chord"],1e-5,metrics)
                self.assertLess(metrics["swept"],1e-5,metrics)

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"),
                         "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_native_wts_roll_plays_real_distinct_pitches_velocity_and_gates(self):
        from playwright.sync_api import expect, sync_playwright

        song = sim.new_backbeat()
        with tempfile.TemporaryDirectory() as card, running(card,native_grid=True) as url, sync_playwright() as pw:
            call(url,song)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page(viewport={"width":1440,"height":1150})
                def probe(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
window.wtsRollTrace=[];
const originalWtsStart=Jacquard.prototype.start;
Jacquard.prototype.start=function(pitch,velocity){
  const release=originalWtsStart.call(this,pitch,velocity);
  const entry={pitch,velocity,on:this.ctx.currentTime,off:null};
  wtsRollTrace.push(entry);
  return ()=>{entry.off=this.ctx.currentTime;return release();};
};
""")
                page.route("**/jacquard.js",probe)
                def spectrum(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
window.wtsRollSpectrum=[];
window.wtsIsolationDrums=[];
const originalDrum=AudioRig.prototype.drum;
AudioRig.prototype.drum=function(sound,velocity,at,macro,lane,...rest){
  const source=originalDrum.call(this,sound,velocity,at,macro,lane,...rest);
  if(source)wtsIsolationDrums.push({lane,at,velocity});
  return source;
};
const priorEnable=AudioRig.prototype.enable;
AudioRig.prototype.enable=async function(...args){
  await priorEnable.apply(this,args);
  if(this.wtsRollMeter)return;
  const c=this.ctx,meter=this.wtsRollMeter=c.createAnalyser();
  meter.fftSize=4096;meter.smoothingTimeConstant=0;
  this.wtsTape.input.connect(meter); // Only the actual WTS audio bus.
  const f=new Float32Array(meter.frequencyBinCount);
  const peak=hz=>{
    const bin=Math.round(hz*meter.fftSize/c.sampleRate);
    return 10**(Math.max(...f.slice(bin-1,bin+2))/20);
  };
  function read(){
    meter.getFloatFrequencyData(f);
    wtsRollSpectrum.push({at:c.currentTime,c4:peak(261.626),ds4:peak(311.127)});
    requestAnimationFrame(read);
  }
  read();
};
""")
                page.route("**/audio.js",spectrum)
                def draft_probe(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+
                                  "\nwindow.wtsRollDraft=()=>nativeWtsRoll.snapshot();")
                page.route("**/lab.js",draft_probe)
                delayed,edges,length_replies=[],[],[]
                def delay_velocity(route):
                    data=route.request.post_data_json
                    if data.get("kind")=="panel":
                        edges.append((data["group"],data["index"],data["value"]))
                    if data.get("kind")=="panel" and data.get("group")==5 and data.get("index")==1:
                        delayed.append((route,route.fetch()))
                    elif data.get("kind")=="panel" and data.get("group")==5 and data.get("index")==3:
                        response=route.fetch()
                        length_replies.extend(response.json()["midi"])
                        route.fulfill(response=response)
                    else:
                        route.continue_()
                page.route("**/api/simulator/native-grid?*",delay_velocity)
                page.goto(url+"/")
                native=page.locator("#nativeGrid")
                expect(native.locator("output").last).to_contain_text("Drum Kit")
                sample=native.get_by_role("button",name="Sample Sample Mode")
                sample.hover()
                page.mouse.down()
                native.get_by_role("button",name="Number 2",exact=True).press("Enter")
                page.mouse.up()
                expect(native.locator("output").last).to_contain_text("Slot 2 · WTS")
                native.get_by_role("button",name="Row 4 pad 1",exact=True).click()
                d4=native.get_by_role("button",name="Row 2 pad 1",exact=True)
                d4.click()
                d4.hover()
                page.mouse.down()
                pitch=native.get_by_role("slider",name="Pitch",exact=True)
                expect(pitch).to_be_enabled()
                pitch.press("ArrowUp")
                page.wait_for_function("wtsRollDraft().some(n=>n[1]===63)")
                velocity=native.get_by_role("slider",name="Velocity",exact=True)
                velocity.press("End")
                for _ in range(100):
                    if delayed:
                        break
                    page.wait_for_timeout(15)
                self.assertEqual(len(delayed),1)
                # A genuine earlier knob turn has an in-flight acknowledgement.
                # Length is accepted while D#4 is still held, then the player
                # releases before that network response arrives.
                length=native.get_by_role("slider",name="Length",exact=True)
                expect(length).to_be_enabled()
                start_edge=len(edges)
                length.press("End")
                page.mouse.up()
                route,response=delayed.pop()
                self.assertTrue(any(w&255==167 for w in response.json()["midi"]))
                route.fulfill(response=response)
                page.wait_for_function("wtsRollDraft().some(n=>n[1]===63&&n[2]===112&&n[3]===21)",timeout=4000)
                for _ in range(100):
                    if (1,8,0) in edges[start_edge:]:
                        break
                    page.wait_for_timeout(15)
                self.assertEqual(edges[start_edge:start_edge+2],[(5,3,16),(1,8,0)])
                self.assertTrue(any(w&255 in (168,169) for w in length_replies))
                expect(page.locator("#nativeWtsStatus")).to_contain_text("2 notes (unsaved)")
                # The lane must keep playing when the player returns to drum controls.
                sample.click()
                native.get_by_role("button",name="Number 1",exact=True).click()
                expect(native.locator("output").last).to_contain_text("Drum Kit")
                native.get_by_role("button",name="Play",exact=True).click()
                page.wait_for_function("wtsRollTrace.length>=2",timeout=7000)
                page.wait_for_function("wtsRollTrace.slice(0,2).every(n=>n.off!==null)")
                notes=sorted(page.evaluate("wtsRollTrace.slice(0,2)"),key=lambda n:n["pitch"])
                self.assertEqual([(n["pitch"],n["velocity"]) for n in notes],[(60,96),(63,112)])
                self.assertAlmostEqual(notes[0]["on"],notes[1]["on"],delta=.035)
                self.assertGreater((notes[1]["off"]-notes[1]["on"])-(notes[0]["off"]-notes[0]["on"]),.25)
                spectra=page.evaluate("wtsRollSpectrum")
                concurrent=[f for f in spectra if notes[0]["on"]+.04<f["at"]<notes[0]["off"]]
                self.assertTrue(any(f["c4"]>.003 and f["ds4"]>.003 for f in concurrent),concurrent)
                sustained=[f for f in spectra if notes[0]["off"]+.18<f["at"]<notes[1]["off"]-.025]
                self.assertTrue(any(f["ds4"]>.003 and f["ds4"]>4*f["c4"] for f in sustained),sustained)
                self.assertTrue(page.evaluate("wtsIsolationDrums.some(n=>n.lane===0)"))
                self.assertFalse(page.evaluate("wtsIsolationDrums.some(n=>n.lane===6)"),
                                 "WTS mailbox note storage must not create a Track 7 drum attack")
                native.get_by_role("button",name="Stop",exact=True).click()
                expect(native).to_have_attribute("data-running","false")
                native.get_by_role("button",name="Setup Save",exact=True).click()
                expect(native.locator("output").last).to_contain_text("Saved Buddy Backbeat")
                saved=call(url)
                self.assertEqual(saved["revision"],2)
                self.assertEqual(saved["pattern"]["steps"][6*64:7*64],song["steps"][6*64:7*64])
                saved_notes=saved["pattern"]["simNativeWts"]
                self.assertEqual([(step,pitch,velocity) for step,pitch,velocity,_ in saved_notes],
                                 [(0,60,96),(0,63,112)])
                self.assertGreater(saved_notes[1][3],saved_notes[0][3])
                native.get_by_role("button",name="Reload Buddy Backbeat",exact=True).click()
                expect(native.locator("output").last).to_contain_text("Drum Kit")
                expect(page.locator("#nativeWtsStatus")).to_contain_text("2 notes (saved to simulated card)")
                native.get_by_role("button",name="Play",exact=True).click()
                page.wait_for_function("wtsRollTrace.length>=4")
                native.get_by_role("button",name="Stop",exact=True).click()
                page.wait_for_function("wtsRollTrace.slice(2,4).every(n=>n.off!==null)")
                stopped=next(n for n in page.evaluate("wtsRollTrace.slice(2,4)") if n["pitch"]==63)
                self.assertLess(stopped["off"]-stopped["on"],.4)
                expect(native).to_have_attribute("data-running","false")
                sample.click()
                native.get_by_role("button",name="Number 2",exact=True).click(delay=800)
                expect(page.locator("#menuTitle")).to_contain_text("Pick engine")
                page.locator("#menuRows").get_by_role("button",name=re.compile(r"^Bass ")).click()
                page.locator("#menuRows").get_by_role("button",name="Apply",exact=True).click()
                expect(page.locator("#menuTitle")).to_have_text("Track 2 · Bass")
                expect(page.locator("#nativeWtsStatus")).to_contain_text("parked")
                before=page.evaluate("wtsRollTrace.length")
                native.get_by_role("button",name="Play",exact=True).click()
                page.wait_for_timeout(450)
                self.assertEqual(page.evaluate("wtsRollTrace.length"),before)
                native.get_by_role("button",name="Stop",exact=True).click()
                with page.expect_response(lambda r: "/api/simulator/native-grid?" in r.url and
                                          r.request.method=="POST" and r.request.post_data_json.get("kind")=="open"):
                    page.locator("#load").click()
                expect(native.locator("output").last).to_contain_text("Drum Kit")
                expect(page.locator("#nativeWtsStatus")).to_contain_text("2 notes (saved to simulated card)")
                before=page.evaluate("wtsRollTrace.length")
                native.get_by_role("button",name="Play",exact=True).click()
                page.wait_for_function("n=>wtsRollTrace.length>=n+2",arg=before)
                page.wait_for_function("n=>wtsRollTrace.slice(n,n+2).every(v=>v.off!==null)",arg=before)
                restored=sorted(page.evaluate("n=>wtsRollTrace.slice(n,n+2)",before),key=lambda n:n["pitch"])
                self.assertEqual([(n["pitch"],n["velocity"]) for n in restored],[(60,96),(63,112)])
                self.assertGreater((restored[1]["off"]-restored[1]["on"])-(restored[0]["off"]-restored[0]["on"]),.25)
                native.get_by_role("button",name="Stop",exact=True).click()
                self.assertEqual(call(url)["revision"],2)
                # A same-pack B must never inherit A's phrase, even on a fresh page.
                other=sim.new_backbeat()
                other["simNativeWts"]=[[0,65,84,9]]
                sim.project_store.save(Path(card,"00_Buddy","Other"),other,dict(sim.IDENTITY,project=2))
                page.goto(url+"/?card=sim&pattern=buddy-backbeat&module=buddy-grid&pack=00_Buddy&project=Other")
                expect(native.locator("output").last).to_contain_text("Drum Kit")
                expect(page.locator("#nativeWtsStatus")).to_contain_text("1 note (saved to simulated card)")
                native.get_by_role("button",name="Play",exact=True).click()
                page.wait_for_function("wtsRollTrace.length>=1")
                self.assertEqual(page.evaluate("wtsRollTrace.slice(0,1).map(n=>[n.pitch,n.velocity])"),[[65,84]])
                native.get_by_role("button",name="Stop",exact=True).click()
                # Return A; fresh page hydrates real guest lights, not merely host audio.
                page.goto(url+"/")
                expect(native.locator("output").last).to_contain_text("Drum Kit")
                expect(page.locator("#nativeWtsStatus")).to_contain_text("2 notes (saved to simulated card)")
                sample.hover()
                page.mouse.down()
                native.get_by_role("button",name="Number 2",exact=True).press("Enter")
                page.mouse.up()
                expect(native.locator("output").last).to_contain_text("Slot 2 · WTS")
                root=native.get_by_role("button",name="Row 4 pad 1",exact=True)
                rest=native.get_by_role("button",name="Row 4 pad 2",exact=True)
                expect(root).not_to_have_css("background-color",rest.evaluate("e=>getComputedStyle(e).backgroundColor"))
                page.locator("#newClearProject").click()
                expect(page.locator("#status")).to_contain_text("New blank project ready")
                page.locator("#save").click()
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["simNativeWts"],[])
                page.reload()
                expect(native.locator("output").last).to_contain_text("Drum Kit")
                expect(page.locator("#nativeWtsStatus")).to_be_hidden()

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"),
                         "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_native_clear_undo_retires_and_restores_guest_roll_without_saving(self):
        from playwright.sync_api import expect, sync_playwright

        song=sim.new_backbeat()
        with tempfile.TemporaryDirectory() as card, running(card,native_grid=True) as url, sync_playwright() as pw:
            call(url,song)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page=browser.new_page(viewport={"width":1440,"height":1150})
                def probe(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"""
window.clearWts=[];
const original=Jacquard.prototype.start;
Jacquard.prototype.start=function(pitch,velocity){
  clearWts.push([pitch,velocity]);
  return original.call(this,pitch,velocity);
};
""")
                page.route("**/jacquard.js",probe)
                page.goto(url+"/")
                native=page.locator("#nativeGrid")
                expect(native.locator("output").last).to_contain_text("Drum Kit")
                kick=native.get_by_role("button",name="Row 1 pad 1",exact=True)
                empty=native.get_by_role("button",name="Row 1 pad 2",exact=True)
                self.assertNotEqual(kick.evaluate("e=>e.style.background"),empty.evaluate("e=>e.style.background"))
                def wts():
                    sample=native.get_by_role("button",name="Sample Sample Mode")
                    sample.hover()
                    page.mouse.down()
                    native.get_by_role("button",name="Number 2",exact=True).press("Enter")
                    page.mouse.up()
                    expect(native.locator("output").last).to_contain_text("Slot 2 · WTS")
                wts()
                native.get_by_role("button",name="Row 4 pad 1",exact=True).click()
                native.get_by_role("button",name="Row 2 pad 1",exact=True).click()
                expect(page.locator("#nativeWtsStatus")).to_contain_text("2 notes (unsaved)")
                page.locator("#newClearProject").click()
                expect(page.locator("#nativeWtsStatus")).to_be_hidden()
                expect(page.locator("#status")).to_contain_text("New blank project ready")
                self.assertEqual(kick.evaluate("e=>e.style.background"),empty.evaluate("e=>e.style.background"))
                wts()
                root=native.get_by_role("button",name="Row 4 pad 1",exact=True)
                rest=native.get_by_role("button",name="Row 4 pad 2",exact=True)
                self.assertEqual(root.evaluate("e=>e.style.background"),rest.evaluate("e=>e.style.background"))
                native.get_by_role("button",name="Play",exact=True).click()
                page.wait_for_timeout(500)
                self.assertEqual(page.evaluate("clearWts.length"),0)
                native.get_by_role("button",name="Stop",exact=True).click()
                page.locator("#undoClearLab").click()
                expect(page.locator("#status")).to_contain_text("Restored cleared project")
                expect(page.locator("#nativeWtsStatus")).to_contain_text("2 notes (unsaved)")
                self.assertNotEqual(kick.evaluate("e=>e.style.background"),empty.evaluate("e=>e.style.background"))
                wts()
                expect(root).not_to_have_css("background-color",rest.evaluate("e=>getComputedStyle(e).backgroundColor"))
                native.get_by_role("button",name="Play",exact=True).click()
                page.wait_for_function("clearWts.length>=2")
                self.assertEqual(sorted(page.evaluate("clearWts.slice(0,2)")),[[60,96],[62,96]])
                native.get_by_role("button",name="Stop",exact=True).click()
                self.assertEqual(call(url)["revision"],1)

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"),
                         "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_buddy_grid_mixer_note_targets_bass_and_k1_changes_arp(self):
        from playwright.sync_api import expect, sync_playwright
        from native_grid import IMAGE_SHA256

        song = sim.new_backbeat()
        with tempfile.TemporaryDirectory() as card, sync_playwright() as pw:
            folder = Path(card, "00_Buddy", "Buddy Backbeat")
            sim.project_store.save(folder, song, sim.IDENTITY)
            with sim.server_for(card, 0, native_grid=True) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
                        page = browser.new_page(has_touch=True, viewport={"width": 1440, "height": 1150})
                        page.add_init_script("""(() => {
                          const Original = window.AudioWorkletNode;
                          window.AudioWorkletNode = class extends Original {
                            constructor(context, name, options) {
                              super(context, name, options);
                              if (name !== "fm1-bass") return;
                              const tap = context.createAnalyser();
                              tap.fftSize = 4096;
                              this.connect(tap);
                              const pcm = new Float32Array(tap.fftSize);
                              window.bassSpectrum = () => {
                                tap.getFloatTimeDomainData(pcm);
                                const score = hz => {
                                  let re = 0, im = 0;
                                  const step = 2 * Math.PI * hz / context.sampleRate;
                                  for (let i = 0; i < pcm.length; i++) {
                                    const value = pcm[i] * (.5 - .5 * Math.cos(2 * Math.PI * i / pcm.length));
                                    re += value * Math.cos(step * i);
                                    im += value * Math.sin(step * i);
                                  }
                                  return Math.hypot(re, im) / pcm.length;
                                };
                                return [score(261.626), score(329.628)];
                              };
                            }
                          };
                        })();""")
                        page.goto(f"http://127.0.0.1:{server.server_port}/")
                        native = page.locator("#nativeGrid")
                        fm = page.frame_locator("#fm")
                        lcd = fm.get_by_role("img", name="FM-1 instrument display")
                        expect(native).to_have_attribute("data-image", IMAGE_SHA256)
                        sample = native.get_by_role("button", name="Sample Sample Mode")
                        two = native.get_by_role("button", name="Number 2", exact=True)
                        mixer = native.get_by_role("button", name=re.compile(r"^Mixer\b"))
                        note = native.get_by_role("button", name=re.compile(r"^Note\b"))
                        cdp = page.context.new_cdp_session(page)

                        def note_request(request, index=9):
                            if request.method != "POST" or "/api/simulator/native-grid?" not in request.url:
                                return False
                            d = request.post_data_json
                            return (d.get("kind"), d.get("group"), d.get("index"), d.get("value")) == (
                                "panel", 2, index, 1)

                        def chord(expected=0x015caf, button=note, index=9):
                            mixer.scroll_into_view_if_needed()
                            def point(locator, ident):
                                box = locator.bounding_box()
                                return dict(x=box["x"]+box["width"]/2, y=box["y"]+box["height"]/2, id=ident)
                            mp, np = point(mixer, 1), point(button, 2)
                            with page.expect_response(lambda response: note_request(response.request, index)) as response:
                                cdp.send("Input.dispatchTouchEvent", dict(type="touchStart", touchPoints=[mp]))
                                cdp.send("Input.dispatchTouchEvent", dict(type="touchStart", touchPoints=[mp, np]))
                            self.assertEqual(response.value.status, 200, response.value.text())
                            midi = response.value.json()["midi"]
                            if index == 9:
                                self.assertEqual([m for m in midi if (m & 0xffff) == 0x5caf], [expected])
                            else:
                                self.assertIn(0x5eaf, [m & 0xffff for m in midi])
                                self.assertFalse(any((m & 0xffff) in (0x5caf, 0x5faf, 0x77af) for m in midi))
                            cdp.send("Input.dispatchTouchEvent", dict(type="touchEnd", touchPoints=[mp]))
                            cdp.send("Input.dispatchTouchEvent", dict(type="touchEnd", touchPoints=[]))
                            page.wait_for_timeout(250)  # let both real release responses and the LCD settle
                            expect(page.get_by_role("dialog", name="Buddy Mixer")).not_to_be_visible()

                        # Exercise every numbered guest slot before assigning Bass.
                        # Empty and non-Bass slots consume the chord without opening either overlay.
                        for slot in range(2, 9):
                            with self.subTest(slot=slot):
                                sample.click()
                                native.get_by_role("button", name=f"Number {slot}", exact=True).click()
                                label = "Slot 2 · WTS" if slot == 2 else f"Slot {slot} ·"
                                expect(native.locator("output").last).to_contain_text(label)
                                if slot == 4:
                                    chord(button=native.get_by_role("button", name="Number 4", exact=True), index=3)
                                chord(expected=((slot - 1) << 16) | 0x5caf)
                                expect(page.locator("#arpPage")).not_to_have_attribute("aria-pressed", "true")

                        sample.click()
                        two.click(delay=800)
                        expect(page.locator("#menuTitle")).to_contain_text("Pick engine")
                        page.locator("#menuRows").get_by_role("button", name=re.compile(r"^Bass ")).click()
                        page.locator("#menuRows").get_by_role("button", name="Apply", exact=True).click()
                        expect(page.locator("#menuTitle")).to_have_text("Track 2 · Bass")
                        native.get_by_role("button", name="Play", exact=True).click()
                        expect(native).to_have_attribute("data-running", "true")
                        chord()
                        expect(lcd).to_contain_text("BASS · TRACK 2")
                        mode = page.locator("#arpMode")
                        expect(mode).to_have_value("0")  # opening never enables the arp
                        fm.locator('[aria-label="K1 Mode"]').press("ArrowUp")
                        expect(mode).to_have_value("1")
                        fm.locator('[aria-label="Menu selection"]').press("ArrowDown")
                        expect(mode).to_have_value("2")
                        fm.locator('[aria-label="K1 Mode"]').press("ArrowDown")
                        expect(mode).to_have_value("1")
                        page.wait_for_function("typeof window.bassSpectrum === 'function'")
                        fm.locator('[aria-label="K1 Mode"]').focus()
                        page.keyboard.down("a")
                        page.keyboard.down("d")
                        try:
                            heard = set()
                            for _ in range(40):
                                c, e = page.evaluate("window.bassSpectrum()")
                                if c > .008 and c > 2*e:
                                    heard.add("C4")
                                if e > .008 and e > 2*c:
                                    heard.add("E4")
                                if len(heard) == 2:
                                    break
                                page.wait_for_timeout(25)
                            self.assertEqual(heard, {"C4", "E4"})
                        finally:
                            page.keyboard.up("d")
                            page.keyboard.up("a")

                        # Negative control: the real guest accepts the chord, but
                        # the reply is labeled for a previously focused slot.
                        page.locator("#engines").click()
                        def wrong_slot(route):
                            if not note_request(route.request):
                                route.continue_()
                                return
                            response = route.fetch()
                            state = response.json()
                            self.assertIn(0x015caf, state["midi"])
                            state["midi"] = [0x025caf if m == 0x015caf else m for m in state["midi"]]
                            route.fulfill(response=response, json=state)
                        page.route("**/api/simulator/native-grid?*", wrong_slot)
                        chord(expected=0x025caf)
                        expect(page.locator("#arpPage")).not_to_have_attribute("aria-pressed", "true")
                        expect(native).to_have_attribute("data-running", "true")
                        self.assertEqual(sim.project_store.load(folder, sim.IDENTITY)[0], song)
                finally:
                    server.shutdown()
                    thread.join()

    def test_interrupted_replacement_preserves_the_whole_previous_pass(self):
        original = backbeat()
        edit = copy.deepcopy(original)
        edit["tracks"][0]["sound"] = 6
        edit["steps"][6]["on"] = True
        edit["organLoop"]["rotor"] = {"15": 28}
        with tempfile.TemporaryDirectory() as card:
            with running(card) as url:
                self.assertEqual(call(url, original)["revision"], 1)
                with patch.object(sim.project_store, "publish", side_effect=OSError("interrupted")):
                    with self.assertRaises(HTTPError) as fail:
                        call(url, edit)
                    self.assertEqual(fail.exception.code, 503)
            with running(card) as url:
                self.assertEqual(call(url), dict(pattern=original, revision=1, recovered=False))
                self.assertEqual(call(url, edit)["revision"], 2)
                broken = copy.deepcopy(edit)
                del broken["organLoop"]["notes"]
                with self.assertRaises(HTTPError) as fail:
                    call(url, broken)
                self.assertEqual(fail.exception.code, 400)
            with running(card) as url:
                self.assertEqual(call(url), dict(pattern=edit, revision=2, recovered=False))

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_extended_mixer_blanks_readings_until_fresh_feed(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
                context = browser.new_context()
                monitor, bridge = context.new_page(), context.new_page()
                errors = []
                monitor.on("pageerror", lambda error: errors.append(str(error)))
                # Only the bridge's broadcast is simulated. The actual Mixer page
                # and its transport, expiry timer and rendering all run unchanged.
                bridge.route(url + "/bridge-fixture", lambda route: route.fulfill(
                    content_type="text/html", body="<title>Bridge feed fixture</title>"))
                bridge.goto(url + "/bridge-fixture")
                bridge.evaluate("window.feed = new BroadcastChannel('circuitbuddy-mixer')")
                monitor.goto(url + "/mixer.html")

                badge = monitor.locator(".full-label")
                slot = monitor.locator("#lanes .strip").nth(1)
                master = monitor.locator("#master")
                cells = master.locator(".cells")
                sends = monitor.locator("#rhythm-sends")
                track2 = sends.locator("tbody tr").nth(1).locator("td")
                faders = monitor.locator("#lanes, #master").get_by_role("slider")
                expect(badge).to_have_text("SIMULATED · NOT CONNECTED")
                expect(faders).to_have_count(17)

                slots = [dict(type=0, engine="Empty", level=None) for _ in range(8)]
                slots[1] = dict(type=2, engine="WTS", level=73, focused=True)
                tracks = [{"track": i, "delay": None, "reverb": None} for i in range(1, 9)]
                tracks[1].update(delay=94, reverb=0)
                snapshot = dict(kind="buddy-mixer", connected=True, mixerOpen=True, slots=slots,
                                output=90, meter=[4, 6],
                                rhythmSends=dict(source="rhythm-midi-cc", active=True, tracks=tracks))

                def post(frame):
                    bridge.evaluate("(frame) => feed.postMessage(frame)", frame)

                post(snapshot)
                expect(badge).to_have_text("LIVE · RIG SYNC")
                expect(slot.locator(".level")).to_have_text("73%")
                expect(master.locator(".level")).to_have_text("90%")
                expect(cells).to_have_attribute("data-blank", "false")
                expect(faders).to_have_count(1)
                trim = slot.get_by_role("slider", name="WTS trim")
                expect(trim).to_be_enabled()
                expect(trim).to_have_value("73")
                sends.get_by_text("Rhythm delay & reverb sends", exact=False).click()
                expect(track2).to_have_text(["94", "0"])

                def check_offline():
                    expect(badge).to_have_text("OFFLINE · READ-ONLY")
                    expect(monitor.locator("#mixer-status")).to_contain_text("waiting for live mixer data")
                    expect(slot.locator(".level")).to_have_text("—")
                    expect(master.locator(".level")).to_have_text("—")
                    expect(cells).to_have_attribute("data-blank", "true")
                    expect(track2).to_have_text(["—", "—"])
                    expect(faders).to_have_count(0)
                    expect(monitor.get_by_role("button", name="Reset demo")).not_to_be_visible()

                post(dict(snapshot, connected=False))
                check_offline()

                new_slots = copy.deepcopy(slots)
                new_slots[1]["level"] = None
                fresh = dict(snapshot, slots=new_slots, output=None, meter=None,
                             rhythmSends=dict(source="rhythm-midi-cc", active=False, tracks=tracks))
                post(fresh)
                expect(badge).to_have_text("LIVE · RIG SYNC")
                expect(slot.locator(".level")).to_have_text("—")
                expect(track2).to_have_text(["—", "—"])
                expect(faders).to_have_count(0)
                new_slots[1]["level"] = 0
                post(dict(fresh, output=88))
                expect(slot.locator(".level")).to_have_text("0%")
                expect(master.locator(".level")).to_have_text("88%")

                expect(faders).to_have_count(1)
                expect(trim).to_be_enabled()
                expect(trim).to_have_value("0")

                # No explicit disconnect this time. The display must still age out
                # the last read even though both same-origin tabs are still open.
                check_offline()
                self.assertFalse(bridge.is_closed())
                self.assertEqual(errors, [])

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_arrhythmia_picker_loaded_pack_and_no_identity(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                group = page.get_by_role("region", name="Rhythm engine availability rehearsal")
                menu = page.locator("#menuRows")
                page.goto(url + "/?rhythm-engine=303&rhythm-assigned-track=4")
                page.locator("#engines").click()
                expect(group.get_by_text("Assigned to Buddy Track 4", exact=False)).to_be_visible()
                expect(group.get_by_role("button", name="303", exact=False)).to_be_enabled()
                for label in ("Formant", "Rings", "FM"):
                    expect(group.get_by_role("button", name=label, exact=True)).to_be_disabled()
                expect(menu.get_by_role("button", name="Organ")).to_be_enabled()
                menu.get_by_role("button", name="Organ").click()
                expect(menu.get_by_role("button", name="Organ")).to_have_attribute("aria-pressed", "true")
                expect(group.get_by_text("Assigned to Buddy Track 4", exact=False)).to_be_visible()
                group.get_by_role("button", name="303", exact=False).click()
                expect(page.locator("#rhythmEngineAvailability")).to_be_focused()
                expect(menu.get_by_role("button", name="Organ")).to_have_attribute("aria-pressed", "true")

                page.goto(url + "/?rhythm-assigned-track=4")
                page.locator("#engines").click()
                expect(group.get_by_text("hasn’t been verified", exact=False)).to_be_visible()
                expect(group.locator("button:disabled")).to_have_count(4)
                self.assertEqual(errors, [])

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_hold_clear_erases_only_the_addressed_step_without_audition(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page(viewport={"width": 1280, "height": 1400}, has_touch=True)
                original = backbeat()
                original["patternLength"] = 24
                cells = original["steps"]
                cells[272] = dict(on=True, velocity=55, repeats=3)
                cells[273] = dict(on=True, velocity=81, repeats=2)
                call(url, original)

                def observe_auditions(route):
                    response = route.fetch()
                    route.fulfill(response=response, body=response.text() + """
window.drumCalls = [];
const originalDrum = AudioRig.prototype.drum;
AudioRig.prototype.drum = function(sound, velocity, time, macros, lane) {
  window.drumCalls.push({ lane, velocity });
  return originalDrum.call(this, sound, velocity, time, macros, lane);
};
""")

                page.route("**/audio.js", observe_auditions)
                page.goto(url + "/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 1")
                clear = page.locator("#clearKey")
                self.assertTrue(clear.is_enabled(), "Clear is disabled")
                page.locator("#bank button").nth(4).click()
                # Track now opens Sample; Patterns returns to the legacy multi-lane grid.
                page.locator("#patternsKey").click()
                page.get_by_role("combobox", name="Demo step page").select_option("2")
                target, neighbor = page.locator("#grid .pad").nth(0), page.locator("#grid .pad").nth(1)
                expect(target).to_have_attribute("aria-pressed", "true")
                expect(neighbor).to_have_attribute("aria-pressed", "true")
                clear.scroll_into_view_if_needed()
                target.scroll_into_view_if_needed()
                clear_box, target_box = clear.bounding_box(), target.bounding_box()
                devtools = page.context.new_cdp_session(page)

                def pt(box, finger):
                    return {"x": box["x"] + box["width"]/2, "y": box["y"] + box["height"]/2, "id": finger}

                one, two = pt(clear_box, 1), pt(target_box, 2)
                devtools.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [one]})
                expect(clear).to_have_attribute("aria-pressed", "true")
                devtools.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [one, two]})
                devtools.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": [two]})
                devtools.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
                expect(clear).to_have_attribute("aria-pressed", "false")
                expect(target).to_have_attribute("aria-pressed", "false")
                expect(neighbor).to_have_attribute("aria-pressed", "true")
                self.assertEqual(page.evaluate("drumCalls"), [])

                devtools.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [one]})
                expect(clear).to_have_attribute("aria-pressed", "true")
                devtools.send("Input.dispatchTouchEvent", {"type": "touchCancel", "touchPoints": []})
                expect(clear).to_have_attribute("aria-pressed", "false")

                shortcut = page.get_by_role("button", name="Clear next step")
                shortcut.click()
                expect(shortcut).to_have_attribute("aria-pressed", "true")
                page.keyboard.press("Escape")
                expect(shortcut).to_have_attribute("aria-pressed", "false")
                shortcut.click()
                target.click()                 # Clearing a blank is not a toggle.
                expect(target).to_have_attribute("aria-pressed", "false")
                expect(shortcut).to_have_attribute("aria-pressed", "false")
                self.assertEqual(page.evaluate("drumCalls"), [])

                page.locator("#save").evaluate("(button) => button.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                saved = call(url)["pattern"]
                expected = copy.deepcopy(cells)
                expected[272] = dict(on=False, velocity=96, repeats=1)
                self.assertEqual(saved["steps"], expected)
                self.assertEqual(saved["tracks"], original["tracks"])
                self.assertEqual(saved["patternLength"], 24)

                page.locator("#play").click()
                page.wait_for_function("drumCalls.some(hit => hit.lane === 4 && hit.velocity === 81)", timeout=10000)
                self.assertFalse(page.evaluate("drumCalls.some(hit => hit.lane === 4 && hit.velocity === 55)"))

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_duplicate_step_retains_source_and_copies_supported_fields(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page(viewport={"width": 1280, "height": 1400}, has_touch=True)
                original = backbeat()
                original["patternLength"] = 24
                source = dict(on=True, velocity=55, repeats=3)
                original["steps"][272] = source
                original["steps"][273] = dict(on=True, velocity=81, repeats=2)
                call(url, original)

                def observe_hits(route):
                    response = route.fetch()
                    route.fulfill(response=response, body=response.text() + """
window.drumCalls = [];
const originalDrum = AudioRig.prototype.drum;
AudioRig.prototype.drum = function(sound, velocity, time, macros, lane) {
  window.drumCalls.push({ lane, velocity, time });
  return originalDrum.call(this, sound, velocity, time, macros, lane);
};
""")

                page.route("**/audio.js", observe_hits)
                page.goto(url + "/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 1")
                duplicate = page.locator("#duplicateKey")
                expect(duplicate).to_be_enabled()
                page.locator("#bank button").nth(4).click()
                # Track now opens Sample; Patterns returns to the legacy multi-lane grid.
                page.locator("#patternsKey").click()
                paging = page.get_by_role("combobox", name="Demo step page")
                paging.select_option("2")
                pads = page.locator("#grid .pad")
                duplicate.scroll_into_view_if_needed()
                pads.nth(0).scroll_into_view_if_needed()
                devtools = page.context.new_cdp_session(page)

                def point(locator, finger):
                    box = locator.bounding_box()
                    return {"x": box["x"] + box["width"]/2, "y": box["y"] + box["height"]/2, "id": finger}

                def touch(kind, points=()):
                    devtools.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": list(points)})

                mod = point(duplicate, 1)
                touch("touchStart", [mod])
                expect(duplicate).to_have_attribute("aria-pressed", "true")

                def tap_pad(i):
                    touch("touchStart", [mod, point(pads.nth(i), 2)])
                    touch("touchEnd", [point(pads.nth(i), 2)])  # Lift the pad finger, not Duplicate.
                    expect(duplicate).to_have_attribute("aria-pressed", "true")

                tap_pad(3)  # Empty pads cannot become the source or toggle on.
                expect(pads.nth(3)).to_have_attribute("aria-pressed", "false")
                tap_pad(0)
                expect(pads.nth(0)).to_have_attribute("aria-label", "Bass step 17 · Copy source")
                tap_pad(1)  # Overwrite a hit.
                tap_pad(8)  # Ignore a different lane.
                tap_pad(2)  # Original source remains available.
                expect(pads.nth(2)).to_have_attribute("aria-pressed", "true")
                expect(pads.nth(8)).to_have_attribute("aria-pressed", "false")
                # Lifting Duplicate before a destination must not replay its release as a toggle.
                touch("touchStart", [mod, point(pads.nth(2), 2)])
                touch("touchEnd", [mod])
                expect(duplicate).to_have_attribute("aria-pressed", "false")
                touch("touchEnd")
                expect(pads.nth(2)).to_have_attribute("aria-pressed", "true")
                expect(pads.nth(0)).to_have_attribute("aria-label", "Bass step 17")

                touch("touchStart", [mod])
                tap_pad(0)
                touch("touchCancel")
                expect(duplicate).to_have_attribute("aria-pressed", "false")
                expect(pads.nth(0)).to_have_attribute("aria-label", "Bass step 17")

                page.keyboard.down("Shift")
                touch("touchStart", [mod])
                page.keyboard.up("Shift")
                tap_pad(0)
                tap_pad(5)
                expect(pads.nth(5)).to_have_attribute("aria-pressed", "false")
                touch("touchEnd")

                shortcut = page.get_by_role("button", name="Duplicate steps", exact=True)
                shortcut.focus()
                page.keyboard.press("Space")
                expect(shortcut).to_have_attribute("aria-pressed", "true")
                pads.nth(0).focus()
                page.keyboard.press("Enter")
                pads.nth(4).click()
                expect(pads.nth(4)).to_have_attribute("aria-pressed", "true")
                page.keyboard.press("Escape")
                expect(shortcut).to_have_attribute("aria-pressed", "false")
                shortcut.click()
                pads.nth(0).click()
                paging.select_option("1")
                expect(shortcut).to_have_attribute("aria-pressed", "false")
                paging.select_option("2")

                shortcut.click()
                pads.nth(0).click()
                clear = page.get_by_role("button", name="Clear next step")
                clear.click()
                expect(shortcut).to_have_attribute("aria-pressed", "false")
                pads.nth(4).click()
                expect(clear).to_have_attribute("aria-pressed", "false")
                expect(pads.nth(4)).to_have_attribute("aria-pressed", "false")
                self.assertEqual(page.evaluate("drumCalls"), [])

                page.locator("#save").evaluate("(button) => button.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                saved = call(url)["pattern"]
                expected = copy.deepcopy(original["steps"])
                expected[273] = expected[274] = source
                expected[276] = dict(on=False, velocity=96, repeats=1)
                self.assertEqual(saved["steps"], expected)
                self.assertEqual(saved["tracks"], original["tracks"])
                self.assertEqual(saved["patternLength"], 24)

                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 2")
                page.locator("#play").click()
                expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
                page.wait_for_function("drumCalls.filter(hit => hit.lane === 4 && hit.velocity === 55).length >= 9", timeout=10000)
                hits = page.evaluate("drumCalls.filter(hit => hit.lane === 4 && hit.velocity === 55).slice(0,9)")
                for left, right in zip(hits, hits[1:]):
                    self.assertAlmostEqual(right["time"] - left["time"], 0.05, places=5)
                self.assertFalse(page.evaluate("drumCalls.some(hit => hit.lane === 4 && hit.velocity === 81)"))
                page.locator("#bank button").nth(4).click()
                # Track now opens Sample; Patterns returns to the legacy multi-lane grid.
                page.locator("#patternsKey").click()
                paging.select_option("2")
                shortcut.click()
                pads.nth(0).click()
                pads.nth(3).click()
                page.keyboard.press("Escape")
                expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
                page.wait_for_function(
                    """after => drumCalls.filter(hit => hit.lane === 4 && hit.velocity === 55 && hit.time > after).length >= 14""",
                    arg=hits[-1]["time"], timeout=12000)
                scheduled = page.evaluate(
                    "() => drumCalls.filter(hit => hit.lane === 4 && hit.velocity === 55).map(hit => hit.time)")
                self.assertTrue(any(abs(t - hits[0]["time"] - 4.05) < 0.00001 for t in scheduled))


    def test_stock_send_validation_rejects_invalid_values(self):
        pattern = backbeat()
        self.assertTrue(sim.valid_snapshot(pattern))  # Legacy project is dry.
        for field in ("stockDelaySend", "stockReverbSend"):
            for value in (-1, 128, 1.5, "12", True, None):
                invalid = copy.deepcopy(pattern)
                invalid["tracks"][2][field] = value
                with self.subTest(field=field, value=value):
                    self.assertFalse(sim.valid_snapshot(invalid))
            for value in (0, 127):
                valid = copy.deepcopy(pattern)
                valid["tracks"][2][field] = value
                self.assertTrue(sim.valid_snapshot(valid))

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_track_fx_saves_independent_stock_sends(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page(viewport={"width": 1320, "height": 1000})
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))

                def observe_sends(route):
                    response = route.fetch()
                    source = response.text() + """
window.sendEdits = [];
const originalSends = AudioRig.prototype.setRhythmSends;
AudioRig.prototype.setRhythmSends = function(lane, sends) {
  window.sendEdits.push([lane, sends]);
  return originalSends.call(this, lane, sends);
};
"""
                    route.fulfill(response=response, body=source)
                page.route("**/audio.js", observe_sends)
                call(url, backbeat())
                page.goto(url + "/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 1")
                page.evaluate("sendEdits.length = 0")
                fx = page.locator("#fxView")
                self.assertTrue(fx.is_enabled(), "Rhythm FX button is disabled")
                fx.click()
                pads = page.get_by_role("group", name="Rhythm Track FX pads")
                knobs = page.locator("#macros .dial:not(.global-knob) input")
                delay = pads.get_by_role("button", name="Pad 11 · Eighth-note Delay")
                room = pads.get_by_role("button", name="Pad 18 · Small Room Reverb")
                expect(pads.get_by_role("button")).to_have_count(32)
                expect(pads.get_by_role("button", name="Pad 1 · Slapback Fast")).to_be_enabled()
                expect(delay).to_have_attribute("aria-pressed", "true")
                self.assertEqual(page.evaluate("sendEdits"), [])
                page.get_by_role("slider", name="Track 2 delay send").press("End")
                expect(knobs.nth(2)).to_have_value("0")
                room.click()
                expect(delay).to_have_attribute("aria-pressed", "false")
                expect(knobs.nth(1)).to_have_value("0")
                page.get_by_role("slider", name="Track 4 reverb send").press("ArrowRight")
                expect(knobs.nth(3)).to_have_value("1")
                delay.click()
                expect(knobs.nth(1)).to_have_value("127")
                self.assertEqual(page.evaluate("sendEdits"), [[1, {"delay": 127}], [3, {"reverb": 1}]])

                fx.press("Shift+Enter")
                side_chain = page.get_by_role("group", name="Rhythm Side Chain pads")
                expect(side_chain).to_be_visible()
                expect(side_chain.get_by_role("button", name="Track 1 Off", exact=True)).to_have_attribute("aria-pressed", "true")
                expect(pads).to_be_hidden()
                self.assertEqual(page.evaluate("sendEdits"), [[1, {"delay": 127}], [3, {"reverb": 1}]])
                page.locator("#mixerKey").press("Shift+Enter")
                expect(side_chain).to_be_hidden()
                expect(pads).to_be_hidden()
                expect(page.get_by_role("group", name="Grid FX demo performance pads")).to_be_visible()
                fx.click()
                expect(delay).to_have_attribute("aria-pressed", "true")
                expect(knobs.nth(1)).to_have_value("127")
                self.assertEqual(call(url)["pattern"], backbeat())
                page.locator("#save").evaluate("(button) => button.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                saved = call(url)["pattern"]
                expected = backbeat()["tracks"]
                expected[1]["stockDelaySend"] = 127
                expected[3]["stockReverbSend"] = 1
                self.assertEqual(saved["tracks"], expected)
                self.assertEqual(saved["steps"], backbeat()["steps"])
                for field in ("delay", "reverb", "laneMix", "rhythmSends"):
                    self.assertNotIn(field, saved)
                # An unsaved edit is discarded when explicitly reloading.
                page.get_by_role("slider", name="Track 2 delay send").press("Home")
                page.locator("#load").evaluate("(button) => button.click()")
                expect(knobs.nth(1)).to_have_value("127")
                room.click()
                expect(knobs.nth(3)).to_have_value("1")
                expect(knobs.nth(1)).to_have_value("0")
                page.locator("#newClearProject").evaluate("(button) => button.click()")
                expect(knobs.nth(3)).to_have_value("0")
                page.locator("#undoClearLab").evaluate("(button) => button.click()")
                expect(knobs.nth(3)).to_have_value("1")
                delay.click()
                expect(knobs.nth(1)).to_have_value("127")
                # A separate context cannot inherit any session/browser values.
                fresh = browser.new_page(viewport={"width": 1320, "height": 1000})
                fresh.route("**/audio.js", observe_sends)
                fresh.goto(url + "/?card=sim&pattern=buddy-backbeat")
                expect(fresh.locator("#status")).to_contain_text("revision 2")
                fresh.locator("#fxView").click()
                expect(fresh.get_by_role("slider", name="Track 2 delay send")).to_have_value("127")
                fresh.get_by_role("button", name="Pad 18 · Small Room Reverb").click()
                expect(fresh.get_by_role("slider", name="Track 4 reverb send")).to_have_value("1")
                applied = fresh.evaluate("sendEdits")
                self.assertIn([1, {"delay": 127, "reverb": 0}], applied)
                self.assertIn([3, {"delay": 0, "reverb": 1}], applied)
                fresh.close()
                # Buddy's preview sends remain session-only, even on a project
                # carrying stock send fields. A Buddy preview must not rewrite them.
                buddy = browser.new_page(viewport={"width": 1320, "height": 1000})
                buddy.goto(url + "/?card=sim&pattern=buddy-backbeat&keys=drums")
                expect(buddy.locator("#status")).to_contain_text("revision 2")
                buddy.locator("#fxView").click()
                buddy_delay = buddy.get_by_role("slider", name="Track 2 delay send")
                expect(buddy_delay).to_have_value("0")
                buddy_delay.press("ArrowRight")
                expect(buddy_delay).to_have_value("1")
                buddy.locator("#load").evaluate("(button) => button.click()")
                expect(buddy_delay).to_have_value("0")
                buddy.close()
                # Same behavior without a server-side simulated card:
                # reopening a browser-saved pattern restores only explicit Save.
                local = browser.new_page(viewport={"width": 1320, "height": 1000})
                local.goto(url + "/?pattern=buddy-backbeat")
                local.locator("#fxView").click()
                local_delay = local.get_by_role("slider", name="Track 2 delay send")
                local_delay.press("End")
                local.locator("#save").evaluate("(button) => button.click()")
                expect(local.locator("#status")).to_contain_text("Saved in this browser")
                local_delay.press("Home")
                local.reload()
                local.locator("#load").evaluate("(button) => button.click()")
                expect(local.locator("#status")).to_contain_text("Reloaded from this browser")
                local.locator("#fxView").click()
                expect(local_delay).to_have_value("127")
                local.close()
                page.locator("#bank button").nth(4).click()
                expect(pads).to_be_hidden()
                expect(knobs.nth(1)).to_have_attribute("aria-label", "Start")
                self.assertEqual(call(url)["pattern"], saved)
                self.assertEqual(errors, [])

    def test_stock_latch_snapshot_rejects_duplicate_family_or_invalid_slot(self):
        pattern = backbeat()
        self.assertTrue(sim.valid_snapshot(pattern))
        for latch in (None, {}, {"version": 2, "enabled": True, "pads": [17]},
                      {"version": 1, "enabled": False, "pads": [17]},
                      {"version": 1, "enabled": True, "pads": [17, 18]},
                      {"version": 1, "enabled": True, "pads": [32, 32]},
                      {"version": 1, "enabled": True, "pads": [16]},
                      {"version": 1, "enabled": True, "pads": [True]},
                      {"version": 1, "enabled": True, "pads": ["17"]},
                      {"version": 1, "enabled": True, "pads": [17], "gain": 9}):
            invalid = dict(pattern, stockGridFxLatch=latch)
            with self.subTest(latch=latch):
                self.assertFalse(sim.valid_snapshot(invalid))
        for latch in ({"version": 1, "enabled": False, "pads": []},
                      {"version": 1, "enabled": True, "pads": []},
                      {"version": 1, "enabled": True, "pads": [17, 24, 27, 29, 32]}):
            self.assertTrue(sim.valid_snapshot(dict(pattern, stockGridFxLatch=latch)))

    def test_stock_grid_latch_legacy_write_preserves_and_invalid_write_refuses(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            pattern = backbeat()
            active = {"version":1,"enabled":True,"pads":[17,24,27,29,32]}
            pattern["stockGridFxLatch"] = active
            call(url, pattern)
            legacy = backbeat()
            call(url, legacy)
            before = call(url)
            self.assertEqual(before["pattern"]["stockGridFxLatch"], active)
            invalid = dict(legacy, stockGridFxLatch={"version":1,"enabled":True,"pads":[17,18]})
            with self.assertRaises(HTTPError) as err:
                call(url, invalid)
            self.assertEqual(err.exception.code, 400)
            self.assertEqual(call(url), before)
            clear = dict(legacy, stockGridFxLatch={"version":1,"enabled":False,"pads":[]})
            call(url, {"revision":before["revision"],"pattern":clear})
            self.assertEqual(call(url)["pattern"]["stockGridFxLatch"],clear["stockGridFxLatch"])

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_stock_grid_fx_latches_follow_saved_project_not_momentary_hold(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                call(url, backbeat())
                sim.project_store.save(Path(card, "00_Buddy", "Other"), sim.new_backbeat(),
                                       dict(sim.IDENTITY, project=2))
                page = browser.new_page(viewport={"width": 1320, "height": 1000})
                def probe(route):
                    response = route.fetch()
                    route.fulfill(response=response, body=response.text() + "\nwindow.gridFxProbe=rig;")
                page.route("**/lab.js", probe)
                page.add_init_script("""(() => {
                    window.gridFxWorkletMessages=[];
                    const Original=window.AudioWorkletNode;
                    window.AudioWorkletNode=class extends Original {
                      constructor(context,name,options){
                        super(context,name,options);
                        if(name==="rhythm-grid-fx"){
                          const base=this.port.postMessage.bind(this.port);
                          this.port.postMessage=(data,...rest)=>{gridFxWorkletMessages.push(data);return base(data,...rest);};
                        }
                      }
                    };
                })()""")
                launch=url+"/?card=sim&pattern=buddy-backbeat"
                page.goto(launch)
                expect(page.locator("#status")).to_contain_text("revision 1")
                shortcut=page.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True)
                shortcut.click()
                fx=page.locator("#fxpad")
                latch=fx.get_by_role("button",name="Pad 16 · Latch")
                labels=["Pad 17 · 1/4 Beat Repeat","Pad 24 · 1/16 Reverser","Pad 27 · 1/16 Gater",
                        "Pad 29 · Light Phaser","Pad 32 · Heavy Vinyl"]
                pads=[fx.get_by_role("button",name=label) for label in labels]
                expected={"version":1,"enabled":True,"pads":[17,24,27,29,32]}
                latch.click()
                for pad in pads: pad.click()
                for pad in pads: expect(pad).to_have_attribute("aria-pressed","true")
                alt=fx.get_by_role("button",name="Pad 22 · 1/16T Beat Repeat")
                alt.hover();page.mouse.down()
                expect(alt).to_have_attribute("aria-pressed","true")
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"],expected)
                page.mouse.up()
                page.locator("#load").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 2")
                for pad in pads: expect(pad).to_have_attribute("aria-pressed","true")
                expect(alt).to_have_attribute("aria-pressed","false")
                # Client validation is independent of the card endpoint. A
                # corrupted saved latch must not retire the currently heard A.
                def corrupt_latch(route):
                    response = route.fetch()
                    data = response.json()
                    data["pattern"]["stockGridFxLatch"] = {"version":1,"enabled":True,"pads":[17,18]}
                    route.fulfill(response=response, json=data)
                page.route("**/api/simulator/buddy-backbeat", corrupt_latch)
                page.locator("#load").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("Invalid stock Grid FX latch")
                for pad in pads: expect(pad).to_have_attribute("aria-pressed","true")
                page.unroute("**/api/simulator/buddy-backbeat",corrupt_latch)
                page.locator("#seqView").click()
                expect(fx).to_be_hidden()
                self.assertTrue(page.evaluate("gridFxProbe.performanceBeatRepeat && gridFxProbe.performanceVinyl"))
                shortcut.click()
                for pad in pads: expect(pad).to_have_attribute("aria-pressed","true")
                page.locator("#newClearProject").evaluate("(b)=>b.click()")
                for pad in pads: expect(pad).to_have_attribute("aria-pressed","false")
                expect(latch).to_have_attribute("aria-pressed","false")
                page.locator("#undoClearLab").evaluate("(b)=>b.click()")
                for pad in pads: expect(pad).to_have_attribute("aria-pressed","true")
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"],expected)
                page.goto(url+"/?card=sim&pattern=buddy-backbeat&pack=00_Buddy&project=Other")
                expect(page.locator("#status")).to_contain_text("revision 1")
                shortcut.click()
                for pad in pads: expect(pad).to_have_attribute("aria-pressed","false")
                expect(latch).to_have_attribute("aria-pressed","false")
                page.goto(launch)
                expect(page.locator("#status")).to_contain_text("revision 2")
                # Restored values apply even before first Grid FX visit or user
                # audio gesture. New worklet must receive project BPM first.
                self.assertTrue(page.evaluate("gridFxProbe.performanceBeatRepeat && gridFxProbe.performanceVinyl"))
                page.locator("#play").click()
                page.wait_for_function("gridFxWorkletMessages.some(m=>m.performanceBeatRepeat===true)")
                messages=page.evaluate("gridFxWorkletMessages")
                self.assertLess(next(i for i,m in enumerate(messages) if m.get("bpm")==100),
                                next(i for i,m in enumerate(messages) if m.get("performanceBeatRepeat") is True))
                page.locator("#play").click()
                shortcut.click()
                for pad in pads: expect(pad).to_have_attribute("aria-pressed","true")
                page.goto(launch+"&keys=drums&view=kit-grid")
                expect(page.locator("#status")).to_contain_text("revision 2")
                shortcut.click()
                self.assertEqual(fx.locator("button:enabled").count(),5)
                self.assertFalse(page.evaluate("!!gridFxProbe.performanceBeatRepeat"))
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"],expected)

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_stock_grid_latch_edit_during_save_remains_unsaved(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                call(url, backbeat())
                page = browser.new_page(viewport={"width":1320,"height":1000})
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 1")
                page.get_by_role("button",name="Shift + Mixer · Grid FX",exact=True).click()
                fx=page.locator("#fxpad")
                latch=fx.get_by_role("button",name="Pad 16 · Latch")
                fast=fx.get_by_role("button",name="Pad 27 · 1/16 Gater")
                slow=fx.get_by_role("button",name="Pad 26 · 1/8 Gater")
                latch.click();fast.click()
                # Delay only delivery of the real successful SAVE response, so
                # a second performance edit happens after A's snapshot was sent.
                page.evaluate("""() => {
                    const original=window.fetch.bind(window);
                    window.deferGridSave=true;
                    window.fetch=async (url,options)=>{
                      const response=await original(url,options);
                      if(window.deferGridSave&&options?.method==="POST"&&String(url).includes("/api/simulator/buddy-backbeat")){
                        window.deferGridSave=false;
                        await new Promise(resolve=>window.finishGridSave=resolve);
                      }
                      return response;
                    };
                }""")
                page.locator("#save").evaluate("(b)=>b.click()")
                page.wait_for_function("!!window.finishGridSave")
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"]["pads"],[27])
                slow.click()
                expect(slow).to_have_attribute("aria-pressed","true")
                page.evaluate("window.finishGridSave()")
                expect(page.locator("#status")).to_contain_text("Unsaved Grid FX changes",timeout=1500)
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"]["pads"],[27])
                page.locator("#save").evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["stockGridFxLatch"]["pads"],[26])

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_simulator_save_ack_preserves_late_mixer_and_tempo_edits(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            a = backbeat()
            call(url, a)
            b = dict(backbeat(), bpm=85)
            sim.project_store.save(Path(card, "01_Other", "Other"), b,
                                   dict(sim.IDENTITY, pack="01_Other"))
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page(viewport={"width": 1320, "height": 1000})
                page.goto(url+"/?card=sim&pattern=buddy-backbeat")
                status = page.locator("#status")
                expect(status).to_contain_text("revision 1")
                page.evaluate("""() => {
                    const original=window.fetch.bind(window);
                    window.deferSave=true;
                    window.fetch=async (url,options)=>{
                      const response=await original(url,options);
                      if(window.deferSave&&options?.method==="POST"&&String(url).includes("/api/simulator/buddy-backbeat")){
                        window.deferSave=false;
                        await new Promise(resolve=>window.finishSave=resolve);
                      }
                      return response;
                    };
                }""")
                save = page.locator("#save")
                save.evaluate("(b)=>b.click()")
                page.wait_for_function("!!window.finishSave")
                first = call(url)
                self.assertEqual((first["revision"],first["pattern"]["master"],first["pattern"]["filter"],first["pattern"]["bpm"]),
                                 (2,72,-7,100))
                master = page.locator("#master")
                master.press("ArrowRight")
                page.locator("#filter").press("ArrowRight")
                tempo = page.locator("#tempo")
                tempo.fill("123")
                tempo.press("Tab")
                page.evaluate("window.finishSave()")
                expect(status).to_contain_text("revision 2")
                expect(status).to_contain_text("Unsaved changes")
                self.assertEqual(call(url), first)

                # A successful older revision must still protect these live
                # edits from an accidental pack switch. Dismissing the real
                # dialog must leave A and the edited controls intact.
                messages = []
                def dismiss(dialog):
                    messages.append(dialog.message)
                    dialog.dismiss()
                page.on("dialog", dismiss)
                def select_b():
                    page.locator("#projects").click(modifiers=["Shift"])
                    page.locator("#grid").get_by_role("button", name="01_Other", exact=True).click()
                    page.locator("#play").click()
                select_b()
                self.assertEqual(len(messages),1)
                self.assertIn("discard unsaved edits",messages[0])
                expect(master).to_have_value("73")
                expect(tempo).to_have_value("123")
                page.keyboard.press("Escape")
                # Filter alone must count as a late project edit too.
                page.evaluate("window.deferSave=true;window.finishSave=null")
                save.evaluate("(b)=>b.click()")
                page.wait_for_function("!!window.finishSave")
                middle = call(url)
                self.assertEqual((middle["pattern"]["master"], middle["pattern"]["filter"], middle["pattern"]["bpm"]),
                                 (73,-6,123))
                page.locator("#filter").press("ArrowRight")
                page.evaluate("window.finishSave()")
                expect(status).to_contain_text("revision 3")
                expect(status).to_contain_text("Unsaved changes")
                self.assertEqual(call(url), middle)
                save.evaluate("(b)=>b.click()")
                expect(status).to_contain_text("revision 4")
                expect(status).not_to_contain_text("Unsaved")
                saved = call(url)
                self.assertEqual((saved["pattern"]["master"],saved["pattern"]["filter"],saved["pattern"]["bpm"]),
                                 (73,-5,123))
                select_b()
                expect(status).to_contain_text("revision 1")
                self.assertEqual(len(messages),1,"no discard prompt after the final Save")
                self.assertEqual(call(url), saved)
                self.assertEqual(sim.project_store.load(Path(card,"01_Other","Other"),
                                                        dict(sim.IDENTITY,pack="01_Other"))[0],b)

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_simulator_browser_save_clears_dirty_flag_only_on_success(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page=browser.new_page()
                def instrument(route):
                    response=route.fetch()
                    route.fulfill(response=response,body=response.text()+"\nwindow.saveProbe=()=>unsaved;")
                page.route("**/lab.js",instrument)
                page.goto(url+"/?pattern=buddy-backbeat")
                page.wait_for_function("!!window.saveProbe")
                page.locator("#master").press("ArrowRight")
                # Master edits are project edits, not transient UI state.
                self.assertTrue(page.evaluate("saveProbe()"))
                save=page.locator("#save")
                save.evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_have_text("Saved in this browser")
                self.assertFalse(page.evaluate("saveProbe()"))
                page.locator("#filter").press("ArrowRight")
                self.assertTrue(page.evaluate("saveProbe()"))
                page.evaluate("""() => {
                    const set=Storage.prototype.setItem;
                    Storage.prototype.setItem=function(...args){
                      Storage.prototype.setItem=set;throw Error("test full storage");
                    };
                }""")
                save.evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_have_text("Browser storage unavailable")
                self.assertTrue(page.evaluate("saveProbe()"))
                save.evaluate("(b)=>b.click()")
                expect(page.locator("#status")).to_have_text("Saved in this browser")
                self.assertFalse(page.evaluate("saveProbe()"))

    def test_stock_mix_validation_rejects_invalid_values(self):
        pattern = backbeat()
        self.assertTrue(sim.valid_snapshot(pattern))
        for field, lo, hi, default in (("stockMixerLevel", 0, 127, 100), ("stockMixerPan", -100, 100, 0)):
            for value in (lo-1, hi+1, 1.5, "12", True, None):
                invalid = copy.deepcopy(pattern)
                invalid["tracks"][2][field] = value
                with self.subTest(field=field, value=value):
                    self.assertFalse(sim.valid_snapshot(invalid))
            for value in (lo, hi, default):
                valid = copy.deepcopy(pattern)
                valid["tracks"][2][field] = value
                self.assertTrue(sim.valid_snapshot(valid))

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_stock_mixer_levels_and_pan_saved(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page(viewport={"width": 1320, "height": 1000})
                def observe_mix(route):
                    response = route.fetch()
                    route.fulfill(response=response, body=response.text() + "\nwindow.mixerProbe=rig;")
                call(url, backbeat())
                page.route("**/lab.js", observe_mix)
                page.goto(url + "/?card=sim&pattern=buddy-backbeat")
                expect(page.locator("#status")).to_contain_text("revision 1")
                def mixer(p):
                    p.locator("#mixerKey").click()
                def knob(p, lane, kind):
                    return p.get_by_label(f"Track {lane} {kind}", exact=True)
                def press(p, element):
                    p.locator(element).evaluate("(button) => button.click()")
                mixer(page)
                expect(knob(page, 1, "level")).to_have_value("100")
                knob(page, 2, "level").press("Home")
                knob(page, 3, "level").press("End")
                page.locator("#first").click()
                knob(page, 3, "pan").press("Home")
                knob(page, 4, "pan").press("End")
                self.assertEqual(call(url)["pattern"], backbeat())
                press(page, "#save")
                expect(page.locator("#status")).to_contain_text("revision 2")
                saved = call(url)["pattern"]
                expected = backbeat()["tracks"]
                expected[1]["stockMixerLevel"] = 0
                expected[2].update(stockMixerLevel=127, stockMixerPan=-100)
                expected[3]["stockMixerPan"] = 100
                self.assertEqual(saved["tracks"], expected)
                self.assertEqual(saved["steps"], backbeat()["steps"])

                # An unsaved change, and New/Clear, must not alter the card.
                knob(page, 4, "pan").press("Home")
                press(page, "#load")
                expect(knob(page, 4, "pan")).to_have_value("100")
                press(page, "#newClearProject")
                expect(knob(page, 4, "pan")).to_have_value("0")
                page.locator("#second").click()
                expect(knob(page, 2, "level")).to_have_value("100")
                press(page, "#undoClearLab")
                expect(knob(page, 2, "level")).to_have_value("0")
                page.locator("#first").click()
                expect(knob(page, 3, "pan")).to_have_value("-100")
                self.assertEqual(call(url)["pattern"], saved)

                fresh = browser.new_page(viewport={"width": 1320, "height": 1000})
                fresh.route("**/lab.js", observe_mix)
                fresh.goto(url + "/?card=sim&pattern=buddy-backbeat")
                expect(fresh.locator("#status")).to_contain_text("revision 2")
                # Render the restored mixer itself, before any new knob edits.
                result = fresh.evaluate("""async () => {
                    const c=new OfflineAudioContext(2,48000,48000), mix=mixerProbe.rhythmMixer;
                    for(const [lane,at] of [[1,.05],[2,.30],[3,.60]]) {
                      const o=c.createOscillator();o.frequency.value=440;
                      o.connect(mix.input(c,c.destination,lane));o.start(at);o.stop(at+.15);
                    }
                    const out=await c.startRendering();
                    return [.08,.33,.63].map(at=>[0,1].map(ch=>{
                      const samples=out.getChannelData(ch).slice(at*48000,(at+.06)*48000);
                      return Math.sqrt(samples.reduce((sum,v)=>sum+v*v,0)/samples.length);
                    }));
                }""")
                self.assertLess(max(result[0]), 1e-6, result)
                self.assertGreater(result[1][0], .5, result)
                self.assertLess(result[1][1], 1e-6, result)
                self.assertGreater(result[2][1], .5, result)
                self.assertLess(result[2][0], 1e-6, result)
                fresh.close()

                # A Buddy view of this card must not restore or rewrite stock trims.
                buddy = browser.new_page(viewport={"width": 1320, "height": 1000})
                buddy.goto(url + "/?card=sim&pattern=buddy-backbeat&keys=drums")
                expect(buddy.locator("#status")).to_contain_text("revision 2")
                mixer(buddy)
                expect(knob(buddy, 2, "level")).to_have_value("100")
                knob(buddy, 2, "level").press("End")
                press(buddy, "#load")
                expect(knob(buddy, 2, "level")).to_have_value("100")
                self.assertEqual(call(url)["pattern"], saved)
                knob(buddy, 2, "level").press("End")
                press(buddy, "#save")
                expect(buddy.locator("#status")).to_contain_text("revision 3")
                self.assertEqual(call(url)["pattern"]["tracks"], saved["tracks"])
                buddy.close()

                # Browser-only explicit Save/Load checks the JS validator too.
                local = browser.new_page(viewport={"width": 1320, "height": 1000})
                local.goto(url + "/?pattern=buddy-backbeat")
                mixer(local)
                knob(local, 2, "level").press("Home")
                local.locator("#first").click()
                knob(local, 3, "pan").press("End")
                press(local, "#save")
                expect(local.locator("#status")).to_contain_text("Saved in this browser")
                local.reload()
                press(local, "#load")
                expect(local.locator("#status")).to_contain_text("Reloaded from this browser")
                mixer(local)
                expect(knob(local, 2, "level")).to_have_value("0")
                local.locator("#first").click()
                expect(knob(local, 3, "pan")).to_have_value("100")
                local.evaluate("""() => {
                    const key='circuitbuddy.pattern.v3', p=JSON.parse(localStorage.getItem(key));
                    p.tracks[2].stockMixerPan=101;localStorage.setItem(key,JSON.stringify(p));
                }""")
                press(local, "#load")
                expect(local.locator("#status")).to_contain_text("Could not read saved pattern")
                expect(knob(local, 3, "pan")).to_have_value("100")

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_buddy_mixer_knobs_target_sample_lanes_and_keep_gestures_separate(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page(viewport={"width": 1400, "height": 1200}, has_touch=True)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(url + "/?engine=organ")
                page.locator("#bank button").nth(4).click()
                knobs = page.locator("#macros .dial:not(.global-knob)")
                knob = knobs.nth(1).locator("i")
                ranges = knobs.locator("input")
                original_macros = ranges.evaluate_all("(inputs) => inputs.map(input => input.value)")
                mixer, dialog = page.locator("#mixerKey"), page.locator("#panelMixer")
                mixer.click()
                expect(dialog).to_be_visible()
                expect(ranges.nth(1)).to_have_attribute("aria-label", "Track 2 level")
                expect(dialog).to_contain_text("Session only")
                ranges.nth(1).focus()
                page.keyboard.press("ArrowDown")
                expect(ranges.nth(1)).to_have_value("99")
                expect(ranges.nth(4)).to_have_value("100")

                knob.scroll_into_view_if_needed()
                box = knob.bounding_box()
                x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
                page.keyboard.down("Shift")
                expect(ranges.nth(1)).to_have_attribute("aria-valuetext", "Center")
                page.mouse.move(x, y)
                page.mouse.down()
                page.mouse.move(x, y - 10)
                page.keyboard.up("Shift")
                expect(ranges.nth(1)).to_have_attribute("aria-label", "Track 2 pan")
                page.mouse.move(x, y - 18)
                expect(ranges.nth(1)).to_have_attribute("aria-valuetext", "Right 18")
                page.mouse.up()
                expect(ranges.nth(1)).to_have_value("99")
                expect(ranges.nth(1)).to_have_attribute("aria-label", "Track 2 level")

                # Two actual contacts: hold the Rhythm Shift key with one finger,
                # turn knob 2 with the other, then cancel both via Chromium.
                cdp = page.context.new_cdp_session(page)
                shift = page.locator("#shiftKey")
                shift_box = shift.bounding_box()
                modifier = {"x": shift_box["x"] + shift_box["width"] / 2,
                            "y": shift_box["y"] + shift_box["height"] / 2, "id": 1}
                turning = {"x": x, "y": y, "id": 2}
                cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [modifier]})
                expect(shift).to_have_attribute("aria-pressed", "true")
                cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [modifier, turning]})
                cdp.send("Input.dispatchTouchEvent", {"type": "touchMove",
                         "touchPoints": [modifier, {**turning, "y": y - 20}]})
                expect(ranges.nth(1)).to_have_attribute("aria-valuetext", "Right 38")
                cdp.send("Input.dispatchTouchEvent", {"type": "touchCancel", "touchPoints": []})
                expect(shift).to_have_attribute("aria-pressed", "false")
                expect(ranges.nth(1)).to_have_value("99")
                page.keyboard.down("Shift")
                expect(ranges.nth(4)).to_have_attribute("aria-valuetext", "Center")
                mixer.click()
                page.keyboard.up("Shift")
                expect(dialog).to_be_hidden()
                expect(page.locator("#fxpad")).to_be_visible()
                self.assertEqual(ranges.evaluate_all("(inputs) => inputs.map(input => input.value)"),
                                 original_macros)

                page.locator("#save").click()
                state = page.evaluate("JSON.parse(localStorage.getItem('circuitbuddy.pattern.v3'))")
                self.assertEqual(state["version"], 3)
                self.assertNotIn("mix", state)
                self.assertNotIn("volume", state["tracks"][1])
                self.assertNotIn("pan", state["tracks"][1])
                page.locator("#load").click()
                mixer.click()
                expect(ranges.nth(1)).to_have_value("100")
                page.keyboard.down("Shift")
                expect(ranges.nth(1)).to_have_attribute("aria-valuetext", "Center")
                page.keyboard.up("Shift")
                page.locator("#sampleKey").click()
                expect(dialog).to_be_hidden()
                self.assertEqual(ranges.evaluate_all("(inputs) => inputs.map(input => input.value)"),
                                 original_macros)

                # Wrap (don't replace) AudioRig's playback to distinguish sound index from lane.
                page.evaluate("""async () => {
                    const {AudioRig} = await import('/audio.js');
                    const realDrum = AudioRig.prototype.drum;
                    window.drumRoutes = [];
                    AudioRig.prototype.drum = function (...args) {
                        drumRoutes.push([args[0], args[4]]);
                        return realDrum.apply(this, args);
                    };
                }""")
                page.locator("#drumSound").select_option("0")
                page.wait_for_function("drumRoutes.some(([sound, lane]) => sound === 0 && lane === 4)")
                page.evaluate("drumRoutes.length = 0")
                page.locator("#grid .pad").first.click()
                page.wait_for_function("drumRoutes.some(([sound, lane]) => sound === 0 && lane === 4)")
                page.evaluate("drumRoutes.length = 0")
                page.locator("#play").click()
                page.wait_for_function("drumRoutes.some(([sound, lane]) => sound === 0 && lane === 4)")
                page.locator("#play").click()
                self.assertEqual(errors, [])

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_virtual_rhythm_buttons_hold_and_release_without_inventing_buddy_arp(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page(viewport={"width": 1400, "height": 1200})
                page.goto(url + "/?pattern=buddy-backbeat")
                shift = page.locator("#shiftKey")
                mixer = page.locator("#mixerKey")
                note = page.locator("#seqView")
                grid_fx = page.locator("#fxpad")
                dialog = page.locator("#panelMixer")

                shift.click()
                expect(shift).to_have_attribute("aria-pressed", "false")
                mixer.hover()
                page.mouse.down()
                expect(dialog).to_be_hidden()
                page.mouse.up()
                expect(dialog).to_be_visible()
                dialog.evaluate("(dialog) => dialog.close()")

                page.keyboard.down("Shift")
                expect(shift).to_have_attribute("aria-pressed", "true")
                mixer.focus()
                page.keyboard.down("Enter")
                expect(grid_fx).to_be_visible()
                page.keyboard.down("Enter")
                page.keyboard.up("Shift")
                page.keyboard.up("Enter")
                expect(shift).to_have_attribute("aria-pressed", "false")
                expect(dialog).to_be_hidden()

                note.click()
                expect(grid_fx).to_be_hidden()
                shortcut = page.get_by_role("button", name="Shift + Mixer · Grid FX", exact=True)
                self.assertTrue(shortcut.evaluate("(button) => !button.closest('.rhythm-case')"))
                shortcut.click()
                expect(grid_fx).to_be_visible()
                expect(dialog).to_be_hidden()

                mixer.hover()
                page.mouse.down()
                mixer.dispatch_event("pointercancel", {"pointerId": 1})
                page.mouse.up()
                expect(dialog).to_be_hidden()
                expect(grid_fx).to_be_visible()

                pads = grid_fx.get_by_role("button")
                self.assertEqual(pads.count(), 32)
                self.assertEqual(grid_fx.evaluate("(grid) => getComputedStyle(grid).gridTemplateColumns.split(' ').length"), 8)
                self.assertEqual(grid_fx.locator("button:enabled").count(), 26)
                edit = grid_fx.get_by_role("button", name="Pad 15 · Edit")
                expect(edit).to_be_enabled()
                expect(edit).to_have_attribute("aria-pressed", "false")
                latch = grid_fx.get_by_role("button", name="Pad 16 · Latch")
                gater = grid_fx.get_by_role("button", name="Pad 27 · 1/16 Gater")
                slow = grid_fx.get_by_role("button", name="Pad 26 · 1/8 Gater")
                fast = grid_fx.get_by_role("button", name="Pad 28 · 1/32 Gater")
                expect(grid_fx.get_by_role("button",name="Pad 25 · 1/4 Gater")).to_be_enabled()
                expect(latch).to_have_attribute("aria-pressed", "false")
                expect(gater).to_have_attribute("aria-pressed", "false")
                page.locator("#save").click()
                page.evaluate("""() => {
                    const key = 'circuitbuddy.pattern.v3';
                    const pattern = JSON.parse(localStorage.getItem(key));
                    pattern.gridEffect = 'Auto Filter';
                    localStorage.setItem(key, JSON.stringify(pattern));
                }""")
                page.locator("#load").click()
                gater.hover()
                page.mouse.down()
                expect(gater).to_have_attribute("aria-pressed", "true")
                page.mouse.up()
                expect(gater).to_have_attribute("aria-pressed", "false")
                gater.hover()
                page.mouse.down()
                gater.dispatch_event("pointercancel", {"pointerId": 1})
                expect(gater).to_have_attribute("aria-pressed", "false")
                page.mouse.up()
                gater.focus()
                page.keyboard.down("Space")
                expect(gater).to_have_attribute("aria-pressed", "true")
                page.keyboard.up("Space")
                expect(gater).to_have_attribute("aria-pressed", "false")

                # Hold two actual panel controls simultaneously. Only the latest
                # variant is active; both release orders must preserve the survivor.
                slow.hover()
                page.mouse.down()
                expect(slow).to_have_attribute("aria-pressed", "true")
                fast.focus()
                page.keyboard.down("Space")
                expect(fast).to_have_attribute("aria-pressed", "true")
                expect(slow).to_have_attribute("aria-pressed", "false")
                self.assertTrue(slow.evaluate("button => button.classList.contains('held')"))
                page.keyboard.up("Space")
                expect(slow).to_have_attribute("aria-pressed", "true")
                page.mouse.up()
                expect(slow).to_have_attribute("aria-pressed", "false")
                slow.hover()
                page.mouse.down()
                fast.focus()
                page.keyboard.down("Space")
                page.mouse.up()
                expect(fast).to_have_attribute("aria-pressed", "true")
                page.keyboard.up("Space")
                expect(fast).to_have_attribute("aria-pressed", "false")
                latch.click()
                slow.click()
                expect(slow).to_have_attribute("aria-pressed", "true")
                fast.click()
                expect(fast).to_have_attribute("aria-pressed", "true")
                expect(slow).to_have_attribute("aria-pressed", "false")
                fast.click()
                expect(fast).to_have_attribute("aria-pressed", "false")
                latch.click()

                latch.click()
                expect(latch).to_have_attribute("aria-pressed", "true")
                gater.click()
                expect(gater).to_have_attribute("aria-pressed", "true")
                gater.hover()
                page.mouse.down()
                expect(gater).to_have_attribute("aria-pressed", "true")
                page.mouse.up()
                expect(gater).to_have_attribute("aria-pressed", "false")
                gater.click()
                latch.click()
                expect(gater).to_have_attribute("aria-pressed", "false")
                latch.click()
                gater.click()
                page.locator("#save").click()
                self.assertEqual(page.evaluate("""() =>
                    JSON.parse(localStorage.getItem('circuitbuddy.pattern.v3')).gridEffect
                """), "Auto Filter")
                page.locator("#load").click()
                expect(gater).to_have_attribute("aria-pressed", "true")
                expect(latch).to_have_attribute("aria-pressed", "true")
                note.click()
                expect(grid_fx).to_be_hidden()
                shortcut.click()
                expect(gater).to_have_attribute("aria-pressed", "true")
                expect(latch).to_have_attribute("aria-pressed", "true")
                for control in ["#sampleKey", "#velocityKey"]:
                    page.locator(control).click()
                    expect(grid_fx).to_be_hidden(timeout=2000)
                    shortcut.click()
                    expect(gater).to_have_attribute("aria-pressed", "true")
                    expect(latch).to_have_attribute("aria-pressed", "true")
                latch.click()
                expect(gater).to_have_attribute("aria-pressed", "false")

                page.goto(url + sim.LAUNCH)
                mixer.hover()
                page.mouse.down()
                note.press("Enter")
                expect(page.locator("#organRoll")).to_be_visible()
                expect(page.locator("#arpControl")).to_be_hidden()
                expect(dialog).to_be_hidden()
                page.mouse.up()
                expect(dialog).to_be_visible()

                mobile = browser.new_page(has_touch=True, is_mobile=True, viewport={"width": 390, "height": 844})
                mobile.goto(url + "/?pattern=buddy-backbeat")
                mobile.locator("#shiftKey").tap()
                expect(mobile.locator("#shiftKey")).to_have_attribute("aria-pressed", "false")
                mobile.get_by_role("button", name="Shift + Mixer · Grid FX", exact=True).tap()
                expect(mobile.locator("#fxpad")).to_be_visible()
                expect(mobile.locator("#panelMixer")).to_be_hidden()
                mobile.locator("#seqView").tap()
                expect(mobile.locator("#fxpad")).to_be_hidden()

    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Set CB_BROWSER_RHYTHM_GESTURE_TEST to run in Playwright")
    def test_virtual_track_tap_latches_and_hold_restores_without_editing_song(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page=browser.new_page(viewport={"width":1400,"height":1200})
                page.goto(url+"/?pattern=buddy-backbeat")
                tracks=page.locator("#bank button")
                track_name=page.locator("#track")
                step_view=page.locator("#stepPage")
                snap=lambda: page.evaluate("JSON.parse(localStorage.getItem('circuitbuddy.pattern.v3'))")
                page.locator("#save").click()
                before=snap()
                tracks.nth(1).click()
                expect(track_name).to_have_text("TRACK 2 / SNARE")
                expect(page.locator("#drumChoice")).to_be_visible()
                expect(tracks.nth(1)).to_have_attribute("aria-pressed","true")
                sample_grid=page.get_by_role("group",name="Rhythm Sample pads")
                expect(sample_grid).to_be_visible()
                expect(sample_grid.get_by_role("button",name="Sample Snare",exact=True)).to_have_attribute("aria-pressed","true")
                expect(sample_grid.locator('[data-sample-step="1"]')).to_be_visible()
                expect(sample_grid.locator('[data-sample-choice]')).to_have_count(16)

                # Separate direct page navigation remains through step 64.
                paging=page.get_by_role("combobox",name="Demo step page")
                assert paging.evaluate("(control) => !control.closest('.rhythm-case')")
                paging.select_option(index=7)
                expect(page.locator("#viewInfo")).to_contain_text("Steps 49–64")
                page.locator("#pageSelect").click()
                expect(page.locator("#viewInfo")).to_contain_text("Steps 1–16")
                paging.select_option(index=1)

                # Pointer hold restores Sample and the exact step/page.
                original_step=page.locator("#step").inner_text()
                tracks.nth(2).hover(); page.mouse.down()
                expect(track_name).to_have_text("TRACK 3 / HAT",timeout=500)
                expect(sample_grid.get_by_role("button",name="Sample Hat",exact=True)).to_have_attribute("aria-pressed","true")
                page.wait_for_timeout(650)
                page.mouse.up()
                expect(sample_grid.get_by_role("button",name="Sample Snare",exact=True)).to_have_attribute("aria-pressed","true")
                expect(track_name).to_have_text("TRACK 2 / SNARE")
                expect(page.locator("#drumChoice")).to_be_visible()
                expect(page.locator("#step")).to_have_text(original_step)

                # Keyboard hold from Note restores Note rather than Sample.
                page.locator("#seqView").click()
                expect(step_view).to_have_attribute("aria-pressed","true")
                tracks.nth(2).focus(); page.keyboard.down("Space")
                expect(track_name).to_have_text("TRACK 3 / HAT",timeout=500)
                expect(page.locator("#drumChoice")).to_be_visible()
                page.wait_for_timeout(650)
                page.keyboard.up("Space")
                expect(track_name).to_have_text("TRACK 2 / SNARE")
                expect(step_view).to_have_attribute("aria-pressed","true")
                expect(sample_grid).to_be_hidden()
                expect(page.locator("#drumChoice")).to_be_hidden()
                expect(page.locator("#step")).to_have_text(original_step)

                # A cancelled preview doesn't latch even if cancelled before 500 ms.
                tracks.nth(3).hover(); page.mouse.down()
                expect(track_name).to_have_text("TRACK 4 / PERC",timeout=500)
                tracks.nth(3).dispatch_event("pointercancel", {"pointerId": 1})
                page.mouse.up()
                expect(track_name).to_have_text("TRACK 2 / SNARE")
                expect(step_view).to_have_attribute("aria-pressed","true")

                page.locator("#save").click()
                assert snap()==before, "track controls must not change song or settings"

                # Holding from FX is a temporary Sample preview, not an exit.
                page.locator("#fxView").click()
                track_fx = page.get_by_role("group", name="Rhythm Track FX pads")
                expect(track_fx).to_be_visible()
                track_fx.get_by_role("button", name="Pad 18 · Small Room Reverb").click()
                tracks.nth(2).hover(); page.mouse.down()
                expect(page.locator("#drumChoice")).to_be_visible()
                expect(track_fx).to_be_hidden()
                page.wait_for_timeout(650); page.mouse.up()
                expect(track_fx).to_be_visible(timeout=750)
                expect(page.locator("#viewInfo")).to_contain_text("Reverb sends")
                expect(track_name).to_have_text("TRACK 2 / SNARE")

                # A tap still commits the Sample view. An FX hold must not
                # restart a latched performance effect on release.
                tracks.nth(1).click()
                expect(track_fx).to_be_hidden()
                expect(page.locator("#drumChoice")).to_be_visible()
                page.get_by_role("button", name="Shift + Mixer · Grid FX", exact=True).click()
                grid_fx = page.locator("#fxpad")
                latch = grid_fx.get_by_role("button", name="Pad 16 · Latch")
                gater = grid_fx.get_by_role("button", name="Pad 27 · 1/16 Gater")
                latch.click(); gater.click()
                expect(gater).to_have_attribute("aria-pressed", "true")
                tracks.nth(2).focus(); page.keyboard.down("Space")
                expect(grid_fx).to_be_hidden()
                page.wait_for_timeout(650); page.keyboard.up("Space")
                expect(grid_fx).to_be_visible(timeout=750)
                expect(latch).to_have_attribute("aria-pressed", "true")
                expect(gater).to_have_attribute("aria-pressed", "true")
                latch.click()
                expect(gater).to_have_attribute("aria-pressed", "false")

                # Use existing hardware panel shortcut to reopen Rings, then preview
                # a drum track while running, leave the synth and transport unchanged.
                page.keyboard.down("Shift"); tracks.nth(4).click(); page.keyboard.up("Shift")
                expect(page.locator("#ringsRoll")).to_be_visible()
                page.locator("#play").click()
                expect(page.locator("#play")).to_have_attribute("aria-label","Stop")
                tracks.nth(4).focus(); page.keyboard.down("Enter")
                expect(page.locator("#drumChoice")).to_be_visible()
                page.wait_for_timeout(650); page.keyboard.up("Enter")
                expect(page.locator("#ringsRoll")).to_be_visible()
                expect(page.locator("#play")).to_have_attribute("aria-label","Stop")
                page.locator("#play").click()

    @unittest.skipUnless(os.getenv("CB_BROWSER_ORGAN_FX_TEST"), "Set CB_BROWSER_ORGAN_FX_TEST to run in Playwright")
    def test_virtual_fm1_fx_follows_organ_without_replacing_track_fx(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()
                page.goto(url + sim.LAUNCH)
                panel_fx = page.frame_locator("#fm").get_by_role("button", name="FX", exact=True)
                expect(page.locator("#organEditPage")).to_be_visible()
                panel_fx.press("Enter")
                expect(page.locator("#organFxTab")).to_have_attribute("aria-pressed", "true")
                expect(page.locator("#organFxPage")).to_be_visible()
                expect(page.locator("#organChorusOn")).to_be_visible()
                expect(page.locator("#trackFxPage")).to_have_attribute("aria-pressed", "false")

                page.locator("#trackFxPage").click()
                expect(page.locator("#menuTitle")).to_have_text("Track FX · Kick")
                expect(page.locator("#trackDrive")).to_be_visible()

                page.goto(url + "/?pattern=buddy-backbeat")
                page.locator("#engines").click()
                page.locator("#menuRows").get_by_role("button", name="WTS", exact=True).click()
                panel_fx.press("Enter")
                expect(page.locator("#inserts")).to_have_attribute("aria-pressed", "true")
                expect(page.locator("#menuTitle")).to_contain_text("FM-1 inserts")
                expect(page.locator("#organControls")).to_be_hidden()

                page.locator("#trackFxPage").click()
                expect(page.locator("#menuTitle")).to_have_text("Track FX · Kick")
                expect(page.locator("#trackDrive")).to_be_visible()

                page.locator("#keySound").select_option("drums")
                panel_fx.press("Enter")
                expect(page.locator("#menuTitle")).to_have_text("Track FX · Kick")
                expect(page.locator("#trackDrive")).to_be_visible()

    @unittest.skipUnless(os.getenv("CB_BROWSER_SAVE_TEST"), "Set CB_BROWSER_SAVE_TEST to run in Playwright")
    def test_one_panel_press_and_cold_reload(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as card, sync_playwright() as pw:
            browser = pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                args=["--mute-audio", "--autoplay-policy=no-user-gesture-required"])
            with running(card) as url:
                ctx = browser.new_context()
                page = ctx.new_page()
                page.goto(url + sim.LAUNCH + "&view=roll")
                page.locator("#grid .pad").nth(6).click()
                page.locator("#sampleKey").click()
                page.locator("#drumSound").select_option("6")
                page.locator("#engines").click()
                page.locator("#organStops").select_option("2")
                lane = page.locator("#organRoll .rotor-steps button")
                lane.nth(8).click()
                lane.nth(12).click()
                page.locator("#arpPage").click()
                page.locator("#arpMode").select_option("2")
                page.locator("#panelSave").click()
                page.wait_for_function("document.querySelector('#status').textContent.includes('revision 1')")
                saved = call(url)["pattern"]
                self.assertTrue(saved["steps"][6]["on"])
                self.assertTrue(saved["steps"][64+4]["on"])
                self.assertEqual(saved["tracks"][0]["sound"], 6)
                self.assertEqual(saved["organ"]["stops"], 2)
                self.assertEqual(saved["engineArps"], {"WTS": 0, "Organ": 2, "Rings": 0})
                self.assertEqual(saved["organLoop"]["rotor"], {"0": 0, "12": 120})
                self.assertEqual(sorted((n["step"], n["pitch"], n["gate"])
                                        for n in saved["organLoop"]["notes"]),
                                 [(0, 53, 8), (0, 57, 8), (0, 60, 8),
                                  (8, 58, 7), (8, 62, 7), (8, 65, 7)])
                self.assertIsNone(page.evaluate("localStorage.getItem('circuitbuddy.pattern.v3')"))
                ctx.close()
            with running(card) as url:
                ctx = browser.new_context()
                page = ctx.new_page()
                page.goto(url + "/?pattern=buddy-backbeat&card=sim&view=roll")
                page.locator("#projects").click()
                page.wait_for_function("document.querySelector('#status').textContent.includes('Loaded Buddy Backbeat')")
                page.locator("#engines").click()
                self.assertEqual(page.locator("#organRoll [data-pitch]").count(), 6)
                self.assertEqual(page.locator("#organStops").input_value(), "2")
                self.assertEqual(page.locator("#drumSound").input_value(), "6")
                self.assertEqual(page.locator("#organRoll .rotor-steps button").nth(12).inner_text(), "120")
                page.locator("#arpPage").click()
                self.assertEqual(page.locator("#arpMode").input_value(), "2")
                page.locator("#panelSave").click()
                page.wait_for_function("document.querySelector('#status').textContent.includes('revision 2')")
                self.assertEqual(call(url)["pattern"], saved)
                ctx.close()
            browser.close()


class BridgeSongSearchTest(unittest.TestCase):
    @unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"), "Opt-in Chromium song library")
    def test_read_only_native_titles_on_usb_bridge(self):
        from functools import partial
        from http.server import ThreadingHTTPServer

        from playwright.sync_api import expect, sync_playwright
        from test_rhythm_mixer_mute_audio import QuietServer

        midi = r"""
        (() => {
          const port=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
          const fi=port("CircuitBuddy FM-1"),fo=port(fi.name),ri=port("Circuit Rhythm"),ro=port(ri.name);
          const access=Object.assign(new EventTarget(),{inputs:[fi,ri],outputs:[fo,ro]});
          const prefix=[240,0,32,41,1,99,3];
          const emit=(...data)=>ri.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
          const reply=(...data)=>emit(...prefix,...data,247);
          const name=text=>Array.from(text,c=>c.charCodeAt(0));
          const crc32=bytes=>{let c=0xffffffff;for(const b of bytes){c^=b;
            for(let i=0;i<8;i++)c=(c>>>1)^(0xedb88320&-(c&1));}return (~c)>>>0;};
          const nib=n=>Array.from({length:8},(_,i)=>(n>>>(28-4*i))&15);
          const pack7=bytes=>{const out=[];for(let i=0;i<bytes.length;i+=7){
            const chunk=bytes.subarray(i,i+7);
            out.push(chunk.reduce((m,b,j)=>m|((b>>7)<<j),0),...chunk.map(b=>b&127));}return out;};
          const native=new Uint8Array(169092),nv=new DataView(native.buffer);
          native.set(name("RUSE"));nv.setUint32(4,native.length,true);nv.setUint32(8,1,true);
          // Shared base PCM 0, a stale rest, and two active Sample Flips in the last pattern.
          native[0x2e4+5]=33;
          const last=0x2e4+7*0x5140+7*0xa28+31*8;
          native[last+2]=1;native[last+5]=127;
          native[last-8+2]=2;native[last-8+5]=6;
          const title=new Uint8Array(4932),tv=new DataView(title.buffer),label=name("Midnight");
          title.set(name("RIFF"));tv.setUint32(4,title.length-8,true);title.set(name("WAVEfmt "),8);
          tv.setUint32(16,16,true);title.set([1,0,1,0,128,187,0,0,0,119,1,0,2,0,16,0],20);
          title.set(name("cbnm"),36);tv.setUint32(40,80,true);title.set(name("CBN1"),44);
          title.set([1,3,0,label.length],48);tv.setUint32(52,crc32(native),true);title.set(label,56);
          tv.setUint32(120,crc32(title.subarray(44,120)),true);
          title.set(name("data"),124);tv.setUint32(128,4800,true);
          const wav=new Uint8Array(46);
          wav.set(title.subarray(0,36));wav[4]=38;wav[5]=0;
          wav.set(name("data"),36);wav[40]=2;
          const fixture=window.songRig={wire:[],emit,hold:false,release:null,native,
            connect(ready){ro.state=ready?"connected":"disconnected";access.dispatchEvent(new Event("statechange"));}};
          fo.send=()=>{};
          ro.send=data=>{
            fixture.wire.push(Array.from(data));
            if(data[6]===73){emit(240,0,32,41,1,99,9,...Array(18).fill(0),3,247);return;}
            if(!prefix.every((v,i)=>data[i]===v))return;
            if(data[7]===64)reply(4);
            if(data[7]===11){
              const send=()=>{
                if(data[8]===2){reply(11,2,2);reply(12,2,3,...name("Rings"));reply(12,2,7,...name("Tape"));}
                else if(data[8]===3){const p=data[9];reply(11,3,p,1,0);
                  reply(12,3,p,p===3?0:63,...name("Same title"));}
                else{const p=data[9];reply(11,5,p,p===3?(fixture.fixed?4:3):0,0);
                  if(p===3){
                    reply(12,5,p,8,...name("08_CB Title 01-0001.wav"));
                    reply(12,5,p,0,...name("00_Kick.wav"));
                    reply(12,5,p,6,...name("06_Hat.wav"));
                    if(fixture.fixed)reply(12,5,p,127,...name("127_Clap.wav"));
                  }}
              };
              if(data[8]===3&&fixture.hold){fixture.hold=false;fixture.release=send;}else send();
            }
            if(data[7]===1){
              const f=data.slice(16,19);
              const bytes=f[0]===3?native:f[2]===8||(f[2]===6&&!fixture.fixed)?title:wav;
              reply(1,...nib(0),...f,1,...nib(bytes.length));
              let count=1;
              for(let i=0;i<bytes.length;i+=7168)reply(2,...nib(count++),...f,...pack7(bytes.subarray(i,i+7168)));
              reply(3,...nib(count),...f,...nib(crc32(bytes)));
            }
          };
          navigator.requestMIDIAccess=async()=>access;
        })();
        """
        web = Path(__file__).resolve().parents[2] / "web"
        handler = partial(QuietServer, directory=str(web))
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None
                ) as browser:
                    page = browser.new_page(viewport={"width": 410, "height": 780})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.add_init_script(midi)
                    page.goto(f"http://127.0.0.1:{server.server_port}/rhythm-samples.html?track-two=off")
                    page.get_by_role("button", name="Connect FM-1 bridge").click()
                    page.get_by_text("Find native Rhythm project names", exact=True).click()
                    scan = page.get_by_role("button", name="Scan saved titles")
                    status = page.locator("#bridgeSongStatus")
                    search = page.get_by_role("searchbox", name="Search saved titles")
                    rows = page.locator("#bridgeSongList button")
                    scan.click()
                    expect(status).to_contain_text("No Stop observed")
                    self.assertEqual(page.evaluate("songRig.wire.filter(d=>d[6]===3)"), [])
                    page.evaluate("songRig.emit(252); songRig.emit(175,112,24)")
                    scan.click()
                    expect(status).to_contain_text("Rhythm reports playing")
                    self.assertEqual(page.evaluate("songRig.wire.filter(d=>d[6]===3)"), [])
                    page.evaluate("songRig.emit(252)")
                    scan.click()
                    expect(rows).to_have_count(2)
                    expect(rows).to_contain_text(["Same title · Pack 4", "Same title · Pack 8"])
                    search.fill("Tape")
                    expect(rows).to_have_count(1)
                    rows.first.click()
                    expect(page.locator("#bridgeSongGuide")).to_contain_text("Projects page 2, pad 32")
                    expect(page.locator("#bridgeSongGuide")).to_contain_text("not verified or loaded")
                    self.assertEqual(
                        page.evaluate("songRig.wire.filter(d=>d[6]===3).map(d=>d[7])"),
                        [64, 11, 65] * 4,
                    )
                    page.evaluate("songRig.hold=true")
                    scan.click()
                    page.wait_for_function("Boolean(songRig.release)")
                    page.evaluate("songRig.emit(250); songRig.emit(252); songRig.release(); songRig.release=null")
                    expect(rows).to_have_count(0)
                    expect(search).to_be_disabled()
                    expect(page.locator("#bridgeSongGuide")).to_be_empty()
                    scan.click()
                    expect(rows).to_have_count(2)
                    page.evaluate("songRig.hold=true")
                    scan.click()
                    page.wait_for_function("Boolean(songRig.release)")
                    page.evaluate("songRig.emit(175,112,24); songRig.release(); songRig.release=null")
                    expect(rows).to_have_count(0)
                    expect(search).to_be_disabled()
                    expect(status).to_contain_text("Rhythm reports playing")
                    page.evaluate("songRig.emit(175,112,16)")
                    scan.click()
                    expect(status).to_contain_text("Rhythm reports playing")
                    page.evaluate("songRig.emit(252)")
                    scan.click()
                    expect(rows).to_have_count(2)
                    page.get_by_role("checkbox", name="Include verified Buddy titles (slower)").check()
                    expect(rows).to_have_count(0)
                    scan.click()
                    expect(rows).to_have_count(2)
                    expect(rows).to_contain_text(["Midnight · Pack 4", "Same title · Pack 8"])
                    search.fill("Same title")
                    expect(rows).to_have_count(2)
                    search.fill("Midnight")
                    expect(rows).to_have_count(1)
                    rows.first.click()
                    expect(page.locator("#bridgeSongGuide")).to_contain_text("Buddy title matched")
                    expect(page.locator("#bridgeSongGuide")).to_contain_text("not verified or loaded")
                    check = page.get_by_role("button", name="Check samples")
                    samples = page.locator("#bridgeSongSamples")
                    page.evaluate("songRig.wire.length=0")
                    check.click()
                    expect(samples).to_contain_text("PCM 6 invalid audio · PCM 127 missing")
                    expect(samples).to_contain_text("restore the pack from backup")
                    self.assertEqual(
                        page.evaluate("songRig.wire.filter(d=>d[6]===3&&d[7]===1).map(d=>d.slice(16,19))"),
                        [[3,3,0], [5,3,8], [5,3,0], [5,3,6], [3,3,0]],
                    )
                    page.evaluate("songRig.fixed=true")
                    check.click()
                    expect(samples).to_contain_text("Checked 3 distinct sample slots")
                    # Replace the project behind an unchanged directory name and title.
                    page.evaluate("songRig.native[100]^=1")
                    check.click()
                    expect(status).to_contain_text("Song or directory changed")
                    expect(samples).to_be_empty()
                    expect(rows).to_have_count(0)
                    page.evaluate("songRig.native[100]^=1")
                    scan.click()
                    expect(rows).to_have_count(2)
                    rows.first.click()
                    page.evaluate("songRig.hold=true")
                    check.click()
                    page.wait_for_function("Boolean(songRig.release)")
                    page.evaluate("songRig.emit(207,6); songRig.release(); songRig.release=null")
                    expect(rows).to_have_count(0)
                    expect(check).to_be_hidden()
                    expect(samples).to_be_empty()
                    expect(status).to_contain_text("project changed")
                    self.assertTrue(page.evaluate("songRig.wire.filter(d=>d[6]===3).every(d=>[1,11,64,65].includes(d[7]))"))
                    page.evaluate("songRig.connect(false)")
                    expect(page.locator("#bridgeSongPanel")).to_be_hidden()
                    expect(rows).to_have_count(0)
                    self.assertEqual(errors, [])
            finally:
                server.shutdown()
                thread.join(timeout=2)
