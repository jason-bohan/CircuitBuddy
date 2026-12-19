"""Browser proof of the guest-confirmed Buddy Grid Track 2 picker and live Bass."""
import importlib.util
import os
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import song_simulator as sim


@unittest.skipUnless(importlib.util.find_spec("unicorn") and os.getenv("CB_BROWSER_TRACK_TWO_PICKER_TEST"),
                     "Install Unicorn and set CB_BROWSER_TRACK_TWO_PICKER_TEST for Chromium")
class TrackTwoPicker(unittest.TestCase):
    @contextmanager
    def panel(self, *, original=None, final_revision=1):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, sync_playwright() as pw:
            folder = Path(card, "00_Buddy", "Buddy Backbeat")
            if original is None:
                original = sim.new_backbeat()
            sim.project_store.save(folder, original, sim.IDENTITY)
            with sim.server_for(card, 0, native_grid=True) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                            args=["--mute-audio"]) as browser:
                        page = browser.new_page()
                        page.set_default_timeout(5000)
                        url = f"http://127.0.0.1:{server.server_port}/"
                        page.goto(url)
                        rhythm = page.locator("#nativeGrid")
                        expect(rhythm.locator("output").last).to_contain_text("Drum Kit")
                        yield page, rhythm, url
                        saved, revision, _ = sim.project_store.load(folder, sim.IDENTITY)
                        self.assertEqual(revision, final_revision)
                        if revision > 1:
                            for field, value in original.items():
                                self.assertEqual(saved[field], value, field)
                        else:
                            self.assertEqual(saved, original)
                finally:
                    server.shutdown()
                    thread.join()

    def press_pointer(self, page, button):
        box = button.bounding_box()
        self.assertIsNotNone(box)
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.down()

    def track_guest(self, page):
        words, held = [], []
        gates = {"delay": False}
        def request(route):
            cmd = route.request.post_data_json
            if all(cmd.get(k)==v for k,v in (("kind","panel"),("group",2),("index",1),("value",1))):
                response = route.fetch()
                words.append(response.json()["midi"])
                if gates["delay"]:
                    held.append((route,response))
                    return
                route.fulfill(response=response)
            else:
                route.continue_()
        page.route("**/api/simulator/native-grid?*", request)
        return words, held, gates

    def monitor_bass(self, page):
        page.evaluate("""() => {
            const RealNode = AudioWorkletNode;
            window.AudioWorkletNode = class extends RealNode {
                constructor(ctx, name, opts) {
                    super(ctx, name, opts);
                    if (name !== 'fm1-bass') return;
                    const analyser = ctx.createAnalyser();
                    this.connect(analyser);
                    const pcm = new Float32Array(analyser.fftSize);
                    window.bassPeak = () => {
                        analyser.getFloatTimeDomainData(pcm);
                        return Math.max(...pcm.map(Math.abs));
                    };
                    const send = this.port.postMessage.bind(this.port);
                    this.port.postMessage = message => {
                        if (message.op === 'cutoff') window.workletCutoff = message.cutoff;
                        if (message.op === 'resonance') window.workletResonance = message.resonance;
                        send(message);
                    };
                }
            };
        }""")

    def test_live_bass_apply_and_restore(self):
        from playwright.sync_api import expect
        with self.panel() as (page, rhythm, _):
            self.monitor_bass(page)
            fm = page.frame_locator("#fm")
            lcd = fm.get_by_role("img", name="FM-1 instrument display")
            n2 = rhythm.get_by_role("button", name="Number 2", exact=True)
            rhythm.get_by_role("button", name="Sample Sample Mode", exact=True).click()
            self.press_pointer(page, n2)
            expect(lcd).to_contain_text("PICK ENGINE · TRACK 2")
            page.mouse.up()
            page.get_by_role("button", name="Bass · Available", exact=True).click()
            expect(lcd).to_contain_text("Staged")
            page.get_by_role("button", name="Apply", exact=True).click()
            expect(lcd).to_contain_text("TRACK 2")
            expect(lcd).to_contain_text("MONO")
            expect(lcd).to_contain_text("K1 Cutoff")
            expect(lcd).to_contain_text("K2 Resonance")
            expect(page.get_by_role("slider", name="K1 Cutoff")).to_have_value("62")
            expect(page.get_by_role("slider", name="K2 Resonance")).to_have_value("38")
            cutoff=page.get_by_role("slider", name="K1 Cutoff")
            resonance=page.get_by_role("slider", name="K2 Resonance")
            knee=lcd.locator("[data-bass-knee]")
            for value in (0,62,127):
                cutoff.fill(str(value))
                expect(lcd.get_by_text(str(value),exact=True)).to_be_visible()
                self.assertAlmostEqual(float(knee.get_attribute("cx")),26+178*value/127,delta=.5)
            for value in (0,38,127):
                resonance.fill(str(value))
                expect(lcd.get_by_text(str(value),exact=True)).to_be_visible()
                self.assertAlmostEqual(float(knee.get_attribute("cy")),89-round(value*14/100),delta=.5)
            expect(fm.get_by_label("K2 Resonance",exact=True)).not_to_have_attribute("aria-disabled","true")
            fm.get_by_role("button", name="HOME", exact=True).focus()
            page.keyboard.down("a")
            page.wait_for_function("window.bassPeak && window.bassPeak() > 0.03")
            page.get_by_role("slider", name="K1 Cutoff").fill("100")
            expect(lcd).to_contain_text("100")
            page.get_by_role("slider", name="K2 Resonance").fill("120")
            expect(lcd).to_contain_text("120")
            page.wait_for_function("window.workletResonance === 120 && window.bassPeak() > 0.03")
            page.keyboard.up("a")
            fm.get_by_label("K1 Cutoff", exact=True).press("ArrowUp")
            expect(lcd).to_contain_text("101")
            fm.get_by_label("K2 Resonance", exact=True).press("ArrowUp")
            expect(lcd).to_contain_text("121")
            page.wait_for_function("window.bassPeak() < 0.002")
            n2.scroll_into_view_if_needed()
            self.press_pointer(page, n2)
            expect(lcd).to_contain_text("PICK ENGINE · TRACK 2")
            page.mouse.up()
            page.get_by_role("button", name="WTS · Available", exact=True).click()
            page.get_by_role("button", name="Apply", exact=True).click()
            expect(lcd).to_contain_text("WTS")

    def test_save_and_cold_recall_bass_cutoff_then_wts(self):
        from playwright.sync_api import expect

        song = sim.new_backbeat()
        song.update(bpm=113, scan=75)
        song["steps"][5].update(on=True, velocity=79)
        song["tracks"][0]["macro"][0] = 87
        with self.panel(original=song, final_revision=3) as (page, rhythm, url):
            browser = page.context.browser

            def select_track(expected_engine):
                status = rhythm.locator("output").last
                expect(status).to_contain_text("Drum Kit")
                rhythm.get_by_role("button", name="Sample Sample Mode", exact=True).click()
                rhythm.get_by_role("button", name="Number 2", exact=True).click()
                expect(status).to_contain_text(f"Slot 2 · {expected_engine}")

            def assign(engine):
                self.press_pointer(page, rhythm.get_by_role("button", name="Number 2", exact=True))
                expect(lcd).to_contain_text("PICK ENGINE · TRACK 2")
                page.mouse.up()
                page.get_by_role("button", name=f"{engine} · Available", exact=True).click()
                fm.get_by_role("button", name="SEL", exact=True).press("Enter")

            def card_after_save(revision, engine):
                expect(page.locator("#status")).to_contain_text(f"revision {revision}")
                card = page.request.get(url.rstrip("/") + sim.API).json()
                self.assertEqual(card["revision"], revision)
                pattern = card["pattern"]
                self.assertEqual(pattern.pop("trackTwo"), {"engine": engine, "cutoff": 101, "resonance": 110})
                return pattern

            def cold_open():
                page.close()
                fresh = browser.new_page()
                fresh.set_default_timeout(5000)
                fresh.goto(url)
                panel = fresh.frame_locator("#fm")
                return fresh, fresh.locator("#nativeGrid"), panel, panel.get_by_role("img", name="FM-1 instrument display")

            fm = page.frame_locator("#fm")
            lcd = fm.get_by_role("img", name="FM-1 instrument display")
            select_track("WTS")
            assign("Bass")
            page.get_by_role("slider", name="K1 Cutoff").fill("101")
            page.get_by_role("slider", name="K2 Resonance").fill("110")
            expect(lcd).to_contain_text("101")
            expect(lcd).to_contain_text("110")
            rhythm.get_by_role("button", name="Setup Save", exact=True).click()
            expect(rhythm.get_by_role("button", name="Reload Buddy Backbeat")).to_be_visible()
            bass_song = card_after_save(2, "Bass")

            page, rhythm, fm, lcd = cold_open()
            self.monitor_bass(page)
            select_track("Bass")
            expect(lcd).to_contain_text("101")
            expect(lcd).to_contain_text("110")
            expect(page.get_by_role("slider", name="K1 Cutoff")).to_have_value("101")
            expect(page.get_by_role("slider", name="K2 Resonance")).to_have_value("110")
            fm.get_by_role("button", name="HOME", exact=True).focus()
            page.keyboard.down("a")
            try:
                page.wait_for_function("window.workletCutoff === 101 && window.workletResonance === 110 && window.bassPeak?.() > 0.03")
            finally:
                page.keyboard.up("a")
            page.wait_for_function("window.bassPeak() < 0.002")

            assign("WTS")
            expect(lcd).to_contain_text("WTS")
            fm.get_by_role("button", name="SAVE", exact=True).press("Enter")
            self.assertEqual(card_after_save(3, "WTS"), bass_song)
            page, rhythm, fm, lcd = cold_open()
            select_track("WTS")
            expect(lcd).to_contain_text("WTS")

    def test_bass_load_cannot_win_after_focus_moves(self):
        from playwright.sync_api import expect
        with self.panel() as (page, rhythm, _):
            fm = page.frame_locator("#fm")
            lcd = fm.get_by_role("img", name="FM-1 instrument display")
            page.evaluate("""() => {
                const Base=AudioWorkletNode;window.canceledBass=0;
                window.AudioWorkletNode=class extends Base {
                    constructor(ctx,name,opts){super(ctx,name,opts);if(name==='fm1-bass'){
                        const send=this.port.postMessage.bind(this.port);
                        this.port.postMessage=(m)=>{if(m.op==='dispose')window.canceledBass++;send(m);};
                    }}
                };
            }""")
            held = []
            def postpone(route):
                held.append((route, route.fetch()))
            page.route("**/bass.wasm", postpone)
            rhythm.get_by_role("button", name="Sample Sample Mode", exact=True).click()
            self.press_pointer(page, rhythm.get_by_role("button", name="Number 2", exact=True))
            expect(lcd).to_contain_text("PICK ENGINE · TRACK 2")
            page.mouse.up()
            page.get_by_role("button", name="Bass · Available", exact=True).click()
            page.get_by_role("button", name="Apply", exact=True).click()
            expect(lcd).to_contain_text("Loading…")
            page.wait_for_timeout(200)
            self.assertEqual(len(held), 1)
            rhythm.get_by_role("button", name="Number 1", exact=True).click()
            expect(rhythm.locator("output").last).to_contain_text("Drum Kit")
            route, response = held.pop()
            route.fulfill(response=response)
            page.wait_for_function("window.canceledBass===1")
            rhythm.get_by_role("button", name="Number 2", exact=True).click()
            expect(rhythm.locator("output").last).to_contain_text("Slot 2 · WTS")
            expect(lcd).not_to_contain_text("K1 Cutoff")

    def test_sample_tap_long_hold_picker_scope_fx_and_note(self):
        from playwright.sync_api import expect

        with self.panel() as (page, rhythm, _):
            words, _, _ = self.track_guest(page)
            fm = page.frame_locator("#fm")
            title = page.locator("#menuTitle")
            lcd = fm.get_by_role("img", name="FM-1 instrument display")
            status = rhythm.locator("output").last
            number = lambda n: rhythm.get_by_role("button", name=f"Number {n}", exact=True)
            sample = rhythm.get_by_role("button", name="Sample Sample Mode", exact=True)
            fm_fx = fm.get_by_role("button", name="FX", exact=True)

            rhythm.get_by_role("button", name="Play", exact=True).click()
            expect(rhythm).to_have_attribute("data-running", "true")
            sample.click()
            number(1).click()
            expect(status).to_contain_text("Slot 1 · Drum Kit")
            number(2).click()
            expect(status).to_contain_text("Slot 2 · WTS")
            page.wait_for_timeout(650)
            expect(title).not_to_contain_text("Pick engine")
            self.assertTrue({0x015daf, 0x0977af}.issubset(words[-1]))

            self.press_pointer(page, number(2))
            page.wait_for_timeout(200)
            expect(title).not_to_contain_text("Pick engine")
            expect(lcd).to_contain_text("PICK ENGINE · TRACK 2")
            expect(page.locator("#enlargedDisplay")).to_contain_text("PICK ENGINE · TRACK 2")
            page.mouse.up()
            expect(title).to_have_text("Pick engine · Track 2")
            expect(page.locator("#menuRows").get_by_role("button", name="WTS · Current")).to_be_disabled()
            expect(page.locator("#menuRows").get_by_role("button", name="Bass · Available")).to_be_enabled()
            fm.get_by_role("button", name="SEL", exact=True).press("Enter")
            fm.get_by_label("Menu selection", exact=True).press("ArrowUp")
            expect(title).to_have_text("Pick engine · Track 2")
            fm.get_by_role("button", name="SEQ", exact=True).press("Enter")
            expect(title).not_to_contain_text("Pick engine")
            expect(status).to_contain_text("Slot 2 · WTS")
            fm_fx.press("Enter")
            expect(title).to_contain_text("FM-1 inserts")
            rhythm.get_by_role("button", name="FX Side Chain").click()
            expect(title).to_contain_text("FM-1 inserts")

            before = len(words)
            number(2).focus()
            page.keyboard.down("Space")
            try:
                page.keyboard.down("Space")
                expect(lcd).to_contain_text("PICK ENGINE · TRACK 2")
                self.assertEqual(len(words), before+1)
            finally:
                page.keyboard.up("Space")
            fm.get_by_role("button", name="HOME", exact=True).press("Enter")
            expect(title).not_to_contain_text("Pick engine")

            rhythm.get_by_role("button", name="Note Expand").click()
            self.press_pointer(page, number(2))
            page.wait_for_timeout(650)
            page.mouse.up()
            expect(title).not_to_contain_text("Pick engine")
            self.assertIn(0x095daf, words[-1])
            self.assertNotIn(0x015daf, words[-1])
            expect(status).to_contain_text("Slot 2 · WTS")

            sample.click()
            number(1).click()
            expect(status).to_contain_text("Slot 1 · Drum Kit")
            fm_fx.press("Enter")
            expect(title).to_have_text("Track FX · Kick")
            rhythm.get_by_role("button", name="FX Side Chain").click()
            expect(title).to_have_text("Track FX · Kick")
            expect(rhythm).to_have_attribute("data-running", "true")

    def test_real_late_replies_cancel_exit_and_reload(self):
        from playwright.sync_api import expect

        with self.panel() as (page, rhythm, url):
            words, held, gates = self.track_guest(page)
            title = page.locator("#menuTitle")
            status = rhythm.locator("output").last
            number = lambda n: rhythm.get_by_role("button", name=f"Number {n}", exact=True)
            rhythm.get_by_role("button", name="Sample Sample Mode", exact=True).click()
            number(1).click()

            def wait_then_confirm():
                page.wait_for_timeout(650)
                self.assertEqual(len(held), 1)
                self.assertTrue({0x015daf,0x0977af}.issubset(words[-1]))
                expect(title).not_to_contain_text("Pick engine")
                route, response = held.pop()
                route.fulfill(response=response)

            gates["delay"] = True
            self.press_pointer(page, number(2))
            wait_then_confirm()
            expect(title).to_have_text("Pick engine · Track 2")
            page.mouse.up()
            page.locator("#menuRows").get_by_role("button", name="Back", exact=True).click()

            for action in ("release", "pointercancel", "blur"):
                number(1).click()
                expect(status).to_contain_text("Slot 1 · Drum Kit")
                self.press_pointer(page, number(2))
                if action=="release":
                    page.mouse.up()
                elif action=="pointercancel":
                    number(2).dispatch_event("pointercancel", {"pointerId":1, "pointerType":"mouse"})
                    page.mouse.up()
                else:
                    page.wait_for_timeout(550)
                    page.evaluate("window.dispatchEvent(new Event('blur'))")
                    page.mouse.up()
                wait_then_confirm()
                expect(status).to_contain_text("Slot 2 · WTS")
                expect(title).not_to_contain_text("Pick engine")

            self.press_pointer(page, number(2))
            for _ in range(40):
                if held:
                    break
                page.wait_for_timeout(50)
            self.assertEqual(len(held), 1)
            page.locator("#load").dispatch_event("click")
            expect(status).to_contain_text("Drum Kit")
            wait_then_confirm()
            expect(status).to_contain_text("Drum Kit")
            expect(title).not_to_contain_text("Pick engine")
            page.mouse.up()

            rhythm.get_by_role("button", name="Sample Sample Mode", exact=True).click()
            self.press_pointer(page, number(2))
            rhythm.get_by_role("button", name="Drum Pads Sample Rec", exact=True).dispatch_event("click", {"shiftKey":True})
            wait_then_confirm()
            expect(rhythm).to_be_hidden()
            expect(title).not_to_contain_text("Pick engine")
            page.mouse.up()
            page.goto(url)
            expect(status).to_contain_text("Drum Kit")
            expect(title).not_to_contain_text("Pick engine")

    def test_recording_and_guest_busy_do_not_open_picker(self):
        from playwright.sync_api import expect

        with self.panel() as (page, rhythm, _):
            title = page.locator("#menuTitle")
            status = rhythm.locator("output").last
            number = lambda n: rhythm.get_by_role("button", name=f"Number {n}", exact=True)

            rhythm.get_by_role("button", name="Sample Sample Mode", exact=True).click()
            number(8).click()
            expect(status).to_contain_text("Slot 8 ·")
            rec = rhythm.get_by_role("button", name="Record", exact=True)
            rec.click()
            expect(rec).to_have_attribute("aria-pressed", "true")
            self.press_pointer(page, number(2))
            page.wait_for_timeout(650)
            page.mouse.up()
            expect(rec).to_have_attribute("aria-pressed", "true")
            expect(status).to_contain_text("Slot 8 ·")
            expect(title).not_to_contain_text("Pick engine")
            rec.click()
            number(1).click()
            expect(status).to_contain_text("Slot 1 · Drum Kit")
            words, _, _ = self.track_guest(page)
            drum = rhythm.get_by_role("button", name="Row 1 pad 1", exact=True)
            drum.focus()
            page.keyboard.down("Space")
            try:
                self.press_pointer(page, number(2))
                page.wait_for_timeout(650)
                page.mouse.up()
            finally:
                page.keyboard.up("Space")
            self.assertTrue(words)
            self.assertNotIn(0x015daf, words[-1])
            expect(status).to_contain_text("Slot 1 · Drum Kit")
            expect(title).not_to_contain_text("Pick engine")

    def test_record_replay_and_cold_recall_bass_phrase(self):
        from playwright.sync_api import expect

        song = sim.new_backbeat()
        with self.panel(original=song, final_revision=2) as (page, rhythm, url):
            self.monitor_bass(page)
            fm = page.frame_locator("#fm")
            lcd = fm.get_by_role("img", name="FM-1 instrument display")
            n2 = rhythm.get_by_role("button", name="Number 2", exact=True)
            rec = rhythm.get_by_role("button", name="Record", exact=True)
            play = rhythm.get_by_role("button", name="Play", exact=True)

            rhythm.get_by_role("button", name="Sample Sample Mode", exact=True).click()
            self.press_pointer(page, n2)
            expect(lcd).to_contain_text("PICK ENGINE · TRACK 2")
            page.mouse.up()
            page.get_by_role("button", name="Bass · Available", exact=True).click()
            page.get_by_role("button", name="Apply", exact=True).click()
            expect(lcd).to_contain_text("TRACK 2")
            expect(rec).to_be_enabled()

            rec.click()
            expect(rec).to_have_attribute("aria-pressed", "true")
            play.click()
            fm.get_by_role("button", name="HOME", exact=True).focus()
            page.keyboard.down("a")
            page.wait_for_function("window.bassPeak && window.bassPeak() > 0.03")
            page.wait_for_timeout(160)
            page.keyboard.up("a")
            rec.click()
            expect(rec).to_have_attribute("aria-pressed", "false")
            rhythm.get_by_role("button", name="Stop", exact=True).click()
            page.wait_for_function("window.bassPeak() < 0.002")

            rhythm.get_by_role("button", name="Save", exact=True).click()
            expect(rhythm.locator("output").first).to_contain_text("revision 2")

            page.goto(url)
            self.monitor_bass(page)
            expect(rhythm.locator("output").last).to_contain_text("Drum Kit")
            rhythm.get_by_role("button", name="Play", exact=True).click()
            page.wait_for_function("window.bassPeak && window.bassPeak() > 0.03")
            rhythm.get_by_role("button", name="Stop", exact=True).click()
