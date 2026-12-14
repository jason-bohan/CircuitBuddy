"""Edit a looping Rings take and replay the saved edits in a fresh browser."""
import os
import tempfile
import unittest

from test_rings_project import rings
from test_song_simulator import running


# Observe the pitches and times handed to the real Web Audio sources. Track
# sample identity from its response URL so backing drums never count as plucks.
OBSERVE_ATTACKS = r"""
(() => {
    window.attacks = [];
    const roots = new WeakMap();
    const sounding = new WeakMap();
    const read = Response.prototype.arrayBuffer;
    Response.prototype.arrayBuffer = async function(...args) {
        const data = await read.apply(this, args);
        const key = new URL(this.url).pathname.match(/\/rings-audio\/(\d+)\.wav$/);
        if (key) roots.set(data, Number(key[1]));
        return data;
    };
    const decode = BaseAudioContext.prototype.decodeAudioData;
    BaseAudioContext.prototype.decodeAudioData = async function(data, ...args) {
        const buffer = await decode.call(this, data, ...args);
        if (roots.has(data)) roots.set(buffer, roots.get(data));
        return buffer;
    };
    const start = AudioBufferSourceNode.prototype.start;
    AudioBufferSourceNode.prototype.start = function(...args) {
        if (roots.has(this.buffer)) {
            const pitch = roots.get(this.buffer) + 12 * Math.log2(this.playbackRate.value);
            const event = [Math.round(pitch), Math.max(this.context.currentTime, args[0] || 0), null];
            attacks.push(event);
            sounding.set(this, event);
        }
        return start.apply(this, args);
    };
    const stop = AudioBufferSourceNode.prototype.stop;
    AudioBufferSourceNode.prototype.stop = function(...args) {
        const event = sounding.get(this);
        if (event) event[2] = Math.max(this.context.currentTime, args[0] || 0) - event[1];
        return stop.apply(this, args);
    };
})()
"""


@unittest.skipUnless(os.getenv("CB_BROWSER_RINGS_TEST"), "Set CB_BROWSER_RINGS_TEST for Playwright")
class RingsEditUI(unittest.TestCase):
    @staticmethod
    def roll_notes(page):
        notes = page.locator("#roll rect[data-start][data-pitch]")
        return sorted(notes.evaluate_all("""rects => rects.map(({dataset: d}) =>
            [Number(d.start), Number(d.pitch), Number(d.gate)])"""))

    def check_playback(self, page, expected):
        # Capture two consecutive intervals, including the wrap. The first
        # complete chord can be either triad when an edit lands mid-loop.
        page.evaluate("window.attacks = []")
        page.wait_for_function("attacks.length >= 9", timeout=6500)
        attacks = page.evaluate("attacks.slice(0, 9)")
        groups = [attacks[i:i + 3] for i in (0, 3, 6)]
        pitches = [sorted(p for p, _, _ in group) for group in groups]
        low, high = [60, 64, 67], [62, 65, 69]
        self.assertIn(pitches, ([low, high, low], [high, low, high]))
        times = []
        for group in groups:
            stamps = [at for _, at, _ in group]
            self.assertLess(max(stamps) - min(stamps), 0.040)
            times.append(min(stamps))
        for index in range(2):
            gates = {pitch: gate for _, pitch, gate in expected}
            for pitch, _, duration in groups[index]:
                self.assertIsNotNone(duration, f"MIDI {pitch} was never released")
                self.assertAlmostEqual(duration, gates[pitch] * .15, delta=.065)
            gap = expected[3][0] - expected[0][0]
            steps = gap if pitches[index] == low else 16 - gap
            self.assertAlmostEqual(times[index + 1] - times[index], steps * .15, delta=.065)

    def test_move_chord_and_extend_one_gate_while_playing(self):
        from playwright.sync_api import expect, sync_playwright

        original = [[1, 60, 1], [1, 64, 2], [1, 67, 4],
                    [9, 62, 1], [9, 65, 3], [9, 69, 2]]
        moved = [*original[:3], [10, 62, 1], [10, 65, 3], [10, 69, 2]]
        edited = [*original[:3], [10, 62, 1], [10, 65, 4], [10, 69, 2]]
        lane = dict(length=16, level=75, base=60, notes=[
            dict(step=step, pitch=pitch, gate=gate, velocity=100)
            for step, pitch, gate in original
        ])
        errors = []
        with tempfile.TemporaryDirectory() as card, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                with running(card) as url, browser.new_context() as context:
                    base = rings(url)
                    rings(url, dict(revision=base["revision"], rings=lane, hits=[]))
                    page = context.new_page()
                    page.add_init_script(OBSERVE_ATTACKS)
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    page.goto(url + "/rings.html")
                    expect(page.locator("#projectMessage")).to_contain_text("Loaded")
                    self.assertEqual(self.roll_notes(page), original)
                    page.locator("#play").click()
                    expect(page.locator("#status")).to_contain_text("looping")
                    self.check_playback(page, original)
                    page.locator('#roll [data-start="9"][data-pitch="65"]').click()
                    page.locator("#chordRight").click()
                    self.assertEqual(self.roll_notes(page), moved)
                    page.locator("#gateLonger").click()
                    self.assertEqual(self.roll_notes(page), edited)
                    expect(page.locator("#play")).to_have_attribute("aria-pressed", "true")
                    self.check_playback(page, edited)
                    page.locator("#saveProject").click()
                    expect(page.locator("#projectMessage")).to_contain_text("Saved")

                with running(card) as url, browser.new_context() as context:
                    saved = rings(url)["pattern"]
                    self.assertEqual(sorted([n["step"], n["pitch"], n["gate"]]
                                            for n in saved["rings"]["notes"]), edited)
                    self.assertEqual(saved["steps"], base["pattern"]["steps"])
                    page = context.new_page()
                    page.add_init_script(OBSERVE_ATTACKS)
                    page.on("pageerror", lambda exc: errors.append(str(exc)))
                    page.goto(url + "/rings.html")
                    expect(page.locator("#projectMessage")).to_contain_text("Loaded")
                    self.assertEqual(self.roll_notes(page), edited)
                    page.locator("#play").click()
                    expect(page.locator("#status")).to_contain_text("looping")
                    self.check_playback(page, edited)
                self.assertEqual(errors, [])
