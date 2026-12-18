"""Play Buddy Backbeat while both physical-panel replicas follow the guest's FX target."""
import importlib.util
import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlsplit

from test_song_simulator import sim


@unittest.skipUnless(importlib.util.find_spec("unicorn") and os.getenv("CB_BROWSER_RHYTHM_GESTURE_TEST"),
                     "Install Unicorn and enable Chromium panel checks")
class AstraFxFlow(unittest.TestCase):
    def test_both_fx_buttons_follow_confirmed_wts_and_kit_while_drums_play(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, sync_playwright() as pw:
            folder = Path(card, "00_Buddy", "Buddy Backbeat")
            sim.project_store.save(folder, sim.new_backbeat(), sim.IDENTITY)

            def card_contents():
                return {p.relative_to(folder): p.read_bytes() for p in folder.rglob("*") if p.is_file()}

            before = card_contents()
            with sim.server_for(card, 0, native_grid=True) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                            args=["--mute-audio"]) as browser:
                        page = browser.new_page()
                        self.rehearse(page, f"http://127.0.0.1:{server.server_port}", expect)
                finally:
                    server.shutdown()
                    thread.join()
            self.assertEqual(card_contents(), before)

    def rehearse(self, page, url, expect):
        # Count kit buffers that have reached their scheduled playback time.
        page.add_init_script("""window.drumTimes = [];
            const start = AudioBufferSourceNode.prototype.start;
            AudioBufferSourceNode.prototype.start = function(at, ...args) {
                if (this.buffer?.duration === 0.5) {
                    window.drumTimes.push(at);
                    window.drumClock = this.context;
                }
                return start.call(this, at, ...args);
            };
            window.playedDrums = () => drumTimes.filter(t => t <= drumClock.currentTime).length;
            const fetchNormally = window.fetch.bind(window);
            window.fetch = async (input, init) => {
                const response = await fetchNormally(input, init);
                if (window.delayNumber && response.url.includes('/api/simulator/native-grid?')) {
                    const cmd = JSON.parse(init.body);
                    if (cmd.kind === 'panel' && cmd.group === 2 && cmd.value === 1 &&
                        cmd.index === window.delayNumber - 1) {
                        window.delayNumber = 0;
                        await new Promise(done => { window.confirmSlot = done; });
                    }
                }
                return response;
            };""")
        writes, transport = [], []

        def observe(request):
            if request.method == "POST":
                endpoint = urlsplit(request.url).path
                if endpoint in (sim.API, sim.RINGS_API):
                    writes.append(endpoint)
                if endpoint == "/api/simulator/native-grid":
                    kind = request.post_data_json["kind"]
                    if kind in ("start", "stop"):
                        transport.append(kind)

        page.on("request", observe)
        page.goto(url)
        rhythm = page.locator("#nativeGrid")
        fm = page.frame_locator("#fm")
        lcd = fm.get_by_role("img", name="FM-1 instrument display")

        def capture(name):
            location = os.getenv("CB_ASTRA_SCREENSHOTS")
            if location:
                # The embedded panel scales its LCD to fit the page. Render a
                # snapshot of that frame at its original device resolution.
                lcd.evaluate("""screen => {
                    const frame = screen.cloneNode(true);
                    frame.id = 'astraCapture';
                    frame.removeAttribute('role');
                    frame.removeAttribute('aria-label');
                    frame.style.cssText = 'position:fixed;left:0;top:0;width:240px;height:240px;max-height:none;max-width:none;z-index:10000';
                    parent.document.body.append(frame);
                }""")
                frame = page.locator("#astraCapture")
                try:
                    frame.screenshot(path=Path(location, name + ".png"))
                finally:
                    frame.evaluate("el => el.remove()")

        slot = rhythm.locator("output").last
        rhythm_fx = rhythm.get_by_role("button", name=re.compile(r"^FX\b"))
        fm_fx = fm.get_by_role("button", name="FX", exact=True)
        rhythm.get_by_role("button", name="Play", exact=True).click()
        expect(rhythm).to_have_attribute("data-running", "true")
        page.wait_for_function("drumTimes.length && playedDrums() >= 2")
        rhythm.get_by_role("button", name="Sample Sample Mode").click()

        def select_and_open(number, fx):
            page.evaluate("n => window.delayNumber = n", number)
            rhythm.get_by_role("button", name=f"Number {number}", exact=True).click()
            page.wait_for_function("typeof window.confirmSlot === 'function'")
            fx.click()
            page.evaluate("window.confirmSlot(); window.confirmSlot = null")

        def backing_continues():
            heard = page.evaluate("playedDrums()")
            page.wait_for_function("n => playedDrums() >= n + 2", arg=heard, timeout=5000)
            expect(rhythm).to_have_attribute("data-running", "true")
            self.assertEqual(transport, ["start"])

        # Press FX before the confirmed Number 2 reply reaches the lab.
        select_and_open(2, rhythm_fx)
        expect(slot).to_contain_text("WTS")
        expect(lcd).to_contain_text("WTS · TRACK 2")
        expect(lcd).to_contain_text("Juno chorus")
        expect(page.locator("#chorusMode")).to_have_value("0")
        fm_fx.click()
        expect(lcd).to_contain_text("Juno chorus")
        fm.get_by_label("K1 Mode", exact=True).press("ArrowUp")
        expect(page.locator("#chorusMode")).to_have_value("1")
        fm.get_by_label("K2 Tone", exact=True).press("ArrowUp")
        expect(page.locator("#chorusTone")).to_have_value("71")
        fm.get_by_label("K3 Insert", exact=True).press("ArrowUp")
        expect(lcd).to_contain_text("Insert on")
        capture("wts-fx")
        backing_continues()

        # Reverse the panel roles for the delayed Drum Kit selection.
        select_and_open(1, fm_fx)
        expect(slot).to_contain_text("Drum Kit")
        expect(lcd).to_contain_text("KIT FX · TRACK 1")
        expect(lcd).to_contain_text("Kick")
        rhythm_fx.click()
        expect(lcd).to_contain_text("K1 Drive")
        expect(page.locator("#trackDrive")).to_have_value("0")
        fm.get_by_label("K1 Drive", exact=True).press("ArrowUp")
        expect(page.locator("#trackDrive")).to_have_value("1")
        expect(fm.get_by_label("K2 High-pass", exact=True)).to_be_visible()
        expect(fm.get_by_label("K3 Low-pass", exact=True)).to_be_visible()
        capture("kick-fx")
        backing_continues()

        rhythm.get_by_role("button", name="Number 2", exact=True).click()
        expect(slot).to_contain_text("WTS")
        expect(lcd).to_contain_text("ENGINE · TRACK 2")
        expect(lcd).to_contain_text("WTS")
        capture("wts-home")
        fm_fx.click()
        expect(lcd).to_contain_text("WTS · TRACK 2")
        expect(page.locator("#chorusMode")).to_have_value("1")
        rhythm.get_by_role("button", name="Number 1", exact=True).click()
        expect(slot).to_contain_text("Drum Kit")
        expect(lcd).to_contain_text("KIT · TRACK 1")
        expect(lcd).to_contain_text("Kick")
        capture("kit-home")
        backing_continues()
        rhythm.get_by_role("button", name="Stop", exact=True).click()
        expect(rhythm).to_have_attribute("data-running", "false")
        self.assertEqual(writes, [])
