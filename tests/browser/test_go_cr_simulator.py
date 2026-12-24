"""#504 Go CR in Chromium against the song simulator's Buddy Grid (#541, step 2 of
docs/LINKED_ROUTE_TESTS.md).

The real bridge page (web/rhythm-samples.html) runs in Chromium. Its Web MIDI is
a thin shim with two ends:
- FM-1: the compiled FM-1 host (--serve), driven from this test. Its SysEx goes
  to the page; what the page sends the FM-1 goes back to the host.
- Circuit Rhythm: the song simulator's Buddy Grid session (tools/native_grid.py,
  served by tools/song_simulator.py --native-grid). The page posts the bridge's
  SysEx there; the module's MIDI out and the SDK replies come back as Rhythm input.

So the page's bridge, jacquard-live.js's queue, the HTTP rehearsal endpoint and
the shipped module all take part, as in the browser the owner uses. The lab
page's drawing of the same snapshot is covered by test_song_simulator.py.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests/linked"))
import song_simulator as sim
from chain import BUTTONS, ENCODERS, build_serve_host

LIT = [55, 150, 215]   # a drawn note in a synth slot's Note view
GRID = "/api/simulator/native-grid"

SHIM = r"""(() => {
  const rig = window.__rig = {toFm: [], toRhythm: [], reports: [], errors: [], session: null, snapshot: null, holdStatus: false, heldStatus: []};
  for (const [k, v] of Object.entries(%(storage)s)) localStorage.setItem(k, v);
  const port = (name, id, type) => Object.assign(new EventTarget(), {
    name, id, type, manufacturer: "", version: "", state: "connected", connection: "open",
    open: async () => {}, close: async () => {}});
  const fmIn = port("CircuitBuddy FM-1", "fm-in", "input"), fmOut = port("CircuitBuddy FM-1", "fm-out", "output");
  const crIn = port("Circuit Rhythm", "cr-in", "input"), crOut = port("Circuit Rhythm", "cr-out", "output");
  const deliver = (to, data) => to.dispatchEvent(new MessageEvent("midimessage", {data: Uint8Array.from(data)}));
  let chain = Promise.resolve();
  // One request at a time, in order, as one USB cable would carry them.
  rig.post = cmd => (chain = chain.then(async () => {
    if (!rig.session) return null;
    const res = await fetch("%(grid)s", {method: "POST", headers: {"Content-Type": "application/json"},
                                         body: JSON.stringify({...cmd, session: rig.session})});
    const state = await res.json();
    if (!res.ok) { rig.errors.push(state.error); return state; }
    rig.snapshot = state;
    for (const w of state.midi) deliver(crIn, [w & 255, (w >>> 8) & 127, (w >>> 16) & 127]);
    for (const reply of state.sdk || []) {
      if (rig.holdStatus && reply[6] === 125 && reply[10] === 7 && reply[11] === 64) {
        rig.heldStatus.push(reply); rig.holdStatus = false;
      } else deliver(crIn, reply);
    }
    return state;
  }));
  fmOut.send = data => { rig.toFm.push(Array.from(data)); };
  crOut.send = data => {
    data = Array.from(data);
    rig.toRhythm.push(data);
    if (data[0] === 0xF0) rig.post({kind: "sdk", data});
  };
  rig.fromFm = frames => frames.forEach(f => deliver(fmIn, f));
  rig.fromRhythm = frame => deliver(crIn, frame);
  rig.releaseStatus = () => rig.heldStatus.splice(0).forEach(f => deliver(crIn, f));
  const access = Object.assign(new EventTarget(), {sysexEnabled: true,
    inputs: new Map([["fm-in", fmIn], ["cr-in", crIn]]), outputs: new Map([["fm-out", fmOut], ["cr-out", crOut]])});
  navigator.requestMIDIAccess = async () => access;
  addEventListener("DOMContentLoaded", () => {
    const status = document.querySelector("#status");
    new MutationObserver(() => rig.reports.push(status.textContent)).observe(status, {childList: true, characterData: true, subtree: true});
  });
})();"""

# Card file reads, stubbed with an empty native project: the file protocol (covered by
# the linked tests' synthetic card, tools/rhythm_card.py) is not part of this route. The MIDI routes are the bridge's own.
CARD_FILES = """export * from "./rhythm-sample.js?real";
const project = new Uint8Array(0x29484); project.set(new TextEncoder().encode("RUSE"));
export const rhythmDirectory = async (_,pack) => pack===undefined?[{id:7,name:"Pack 8"}]:[];
export const rhythmProjects = async () => [{id:5,name:"Buddy Backbeat"}];
export const fetchRhythmProject = async () => project;
export const fetchRhythmSample = async () => new Uint8Array(44);
"""

STEP = """([frames, frame]) => {
  const rig = window.__rig;
  rig.fromFm(frames);
  if (frame) rig.post({kind: "frame"});
  const out = rig.toFm; rig.toFm = [];
  return out;
}"""


def storage():
    """Track 3 Bass with MIDI 64 at step 10: the fixture of tests/linked/test_go_cr_chain.py."""
    phrase = {"version": 1, "bars": 1, "notes": {"10": {"pitch": 64, "velocity": 96, "gate": 18}},
              "chords": {}, "automation": {}}
    slots = [None, {"type": 2, "patch": [32, 1, 70]},
             {"type": 4, "patch": [50, 20, 0, 0, 80, 52, 96, 24, 0, 64], "phrase": phrase}]
    return {"circuitbuddy.rhythm.followProject": json.dumps({"pack": 7, "project": 5}),
            "CircuitBuddy.Slots.7.5": json.dumps(slots)}


class Fm1:
    """The compiled FM-1 host in --serve mode, stepped in 10 ms slices."""
    def __init__(self, host, out_dir):
        self.proc = subprocess.Popen([str(host), "--serve", out_dir], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, text=True, bufsize=1)
        self.out = []

    def cmd(self, line, until):
        self.proc.stdin.write(line + "\n")
        self.proc.stdin.flush()
        got = []
        while True:
            text = self.proc.stdout.readline()
            if not text:
                raise AssertionError("FM-1 host stopped")
            got.append(text.rstrip("\n"))
            if until(text):
                return got

    def run(self, ms):
        frames = [list(bytes.fromhex(t[3:])) for t in self.cmd(f"run {ms}", lambda t: t.startswith("ok "))
                  if t.startswith("sx ")]
        self.out += frames
        return frames

    def receive(self, data):
        if data[0] == 0xF0:
            # "sx" has no answer line in --serve: what it causes comes out on the next run.
            self.proc.stdin.write("sx " + bytes(data).hex() + "\n")
            self.proc.stdin.flush()
        else:
            packet = data[0] >> 4 | data[0] << 8 | (data[1] if len(data) > 1 else 0) << 16 | \
                (data[2] if len(data) > 2 else 0) << 24
            self.cmd(f"midi {packet:08x}", lambda t: t.startswith("ok"))

    def value(self, key):
        lines = self.cmd(f"expect {key} -12345", lambda t: "expect" in t or t.startswith("fail"))
        return int(re.search(r"got (-?\d+)", lines[-1]).group(1))

    def buttons(self, *names):
        self.cmd(f"buttons {sum(1 << BUTTONS.index(n) for n in names)}", lambda t: t.startswith("ok"))

    def turn(self, name, steps):
        self.cmd(f"turn {ENCODERS.index(name)} {steps}", lambda t: t.startswith("ok"))

    def close(self):
        try:
            self.proc.stdin.write("quit\n")
            self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except (BrokenPipeError, ValueError, subprocess.TimeoutExpired):
            self.proc.kill()
        self.proc.stdout.close()


@unittest.skipUnless(os.getenv("CB_BROWSER_GO_CR_TEST"), "Set CB_BROWSER_GO_CR_TEST to run in Playwright")
class GoCrSimulator(unittest.TestCase):
    def setUp(self):
        from playwright.sync_api import sync_playwright
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        built = build_serve_host(folder.name)
        host = built[0] if isinstance(built, tuple) else built
        out_dir = Path(folder.name, "fm1-out")
        out_dir.mkdir()
        self.fm1 = Fm1(host, str(out_dir))
        self.addCleanup(self.fm1.close)

        quiet = patch.object(sim.Handler, "log_message", lambda *a: None)
        quiet.start()
        self.addCleanup(quiet.stop)
        card = Path(folder.name, "card")
        song_dir = card / "00_Buddy" / "Buddy Backbeat"
        sim.project_store.save(song_dir, sim.new_backbeat(), sim.IDENTITY)
        server = sim.server_for(card, 0, native_grid=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), thread.join(), server.server_close()))
        self.url = f"http://127.0.0.1:{server.server_port}"
        revision = sim.project_store.load(song_dir, sim.IDENTITY)[1]
        self.session = self.grid({"kind": "open", "revision": revision})["session"]

        pw = sync_playwright().start()
        self.addCleanup(pw.stop)
        browser = pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None)
        self.addCleanup(browser.close)
        self.page = page = browser.new_page()
        page.route(re.compile(r".*/rhythm-sample\.js$"), lambda route: route.fulfill(
            status=200, content_type="text/javascript", body=CARD_FILES))
        page.add_init_script(SHIM % {"storage": json.dumps(storage()), "grid": GRID})
        page.goto(self.url + "/rhythm-samples.html")
        page.evaluate("s => { window.__rig.session = s; }", self.session)
        page.get_by_role("button", name="Connect FM-1 bridge").click()
        page.wait_for_function("document.querySelector('#bridge').textContent === 'Disconnect bridge'")
        page.locator("#kitPanel > summary").click()
        page.locator("#kitProject").select_option("5")
        page.get_by_role("button", name="Follow drum waveforms").click()
        from playwright.sync_api import expect
        expect(page.locator("#followBadge")).to_have_text("Following Pack 8 · Project 6")
        self.pump(400)

    def grid(self, cmd):
        """A command to the Buddy Grid session from outside the page (opening it)."""
        req = Request(self.url + GRID, data=json.dumps(cmd).encode(), headers={"Content-Type": "application/json"})
        with urlopen(req, timeout=5) as response:
            return json.load(response)

    def rhythm(self, cmd):
        """A Rhythm panel input, through the page, so its MIDI reaches the bridge."""
        return self.page.evaluate("cmd => window.__rig.post(cmd)", cmd)

    def tap(self, index):
        self.rhythm({"kind": "panel", "group": 2, "index": index, "value": 1})
        self.rhythm({"kind": "panel", "group": 2, "index": index, "value": 0})
        self.pump(40)

    def pump(self, ms):
        """Step the FM-1 in 10 ms slices beside the page's real time; frame the module about every 30 ms."""
        frames, last = [], 0.0
        for i in range(max(1, ms // 10)):
            frames += self.fm1.run(10)
            now = time.monotonic()
            for data in self.page.evaluate(STEP, [frames, now - last > 0.03]):
                self.fm1.receive(data)
            frames = []
            if now - last > 0.03:
                last = now
            time.sleep(0.004)

    def fm1_tap(self, name):
        self.fm1.buttons(name)
        self.pump(40)
        self.fm1.buttons()
        self.pump(40)

    def state(self):
        return self.page.evaluate("window.__rig.post({kind: 'frame'})")

    def reports(self):
        return self.page.evaluate("window.__rig.reports")

    def fm1_view(self):
        return {key: self.fm1.value(key) for key in
                ("cb_page", "cb_roll_page", "cb_roll_base", "cb_roll_zoom", "cb_detail_gate", "cb_detail_vel")}

    def test_go_cr_restarts_the_simulator_module_in_the_notes_window(self):
        # On the Rhythm: Sample, Track 3, Note. Buddy Grid opens Track 3's Note view.
        for index in (8, 2, 9):
            self.tap(index)
        self.pump(200)
        self.assertIn("Track 3 · Bass", self.reports())
        for _ in range(3):        # Up three times: another window (base 72)
            self.tap(20)
        before = self.state()
        self.assertEqual((before["base"], before["safe"], before["restarts"]), (72, 3, 0))
        # FM-1: zoom to Wide 2-Oct, then SELECT to the note.
        self.fm1_tap("EDIT")
        self.fm1.turn("SELECT", 1)
        self.pump(200)
        self.assertIn([0xF0, 0x7D, 0x43, 0x42, 90, 2, 10, 0xF7], self.fm1.out)
        fm1_before = self.fm1_view()
        sent = self.page.evaluate("window.__rig.toRhythm.length")

        self.fm1_tap("SEL")
        self.assertIn([0xF0, 0x7D, 0x43, 0x42, 0x5B, 2, 10, 64, 0xF7], self.fm1.out)
        deadline = time.monotonic() + 8
        while self.state()["restarts"] == 0 and time.monotonic() < deadline:
            self.pump(100)
        self.pump(300)
        self.assertIn("CR grid -> Step 11 · Page 2 · Base 63", self.reports())
        self.assertEqual(self.page.evaluate("window.__rig.errors"), [])
        upload = self.page.evaluate("n => window.__rig.toRhythm.slice(n)", sent)
        sdk = [0xF0, 0x00, 0x20, 0x29, 0x00, 0x60]
        self.assertTrue(any(m[:7] == sdk + [0x04] for m in upload), "the bridge staged the view")
        self.assertTrue(any(m[:7] == sdk + [0x05] for m in upload), "and restarted Buddy Grid")

        # The simulator's Buddy Grid: Track 3's window at page 2 / base 63, MIDI 64 at
        # step 11 lit (row 2, column 3), and nothing else.
        after = self.state()
        self.assertEqual((after["restarts"], after["module"], after["base"], after["page"]), (1, True, 63, 1))
        self.assertEqual([p for p, rgb in enumerate(after["pads"]) if rgb == LIT], [18])
        self.assertFalse([m for m in upload if m[0] & 0xF0 in (0x80, 0x90)], "no notes to the Rhythm")
        self.assertEqual(self.fm1_view(), fm1_before)

    def test_queued_project_retires_go_cr_before_any_native_image_write(self):
        # Real bridge, compiled FM-1 UI and the simulator's pinned native module.
        for index in (8, 2, 9):
            self.tap(index)
        self.pump(150)
        self.fm1_tap("EDIT")
        self.fm1.turn("SELECT", 1)
        self.pump(150)
        before = self.state()
        self.assertEqual(before["restarts"], 0)
        sent = self.page.evaluate("window.__rig.toRhythm.length")
        self.page.evaluate("window.__rig.holdStatus = true")
        self.fm1_tap("SEL")
        self.page.wait_for_function("window.__rig.heldStatus.length === 1")
        # Real MIDI input event invalidates the bridge's followed project while
        # the native status response is delayed, not a synthetic picker answer.
        self.page.evaluate("window.__rig.fromRhythm([207,70]); window.__rig.releaseStatus();")
        self.pump(450)
        upload = self.page.evaluate("n => window.__rig.toRhythm.slice(n)", sent)
        sdk = [0xF0, 0x00, 0x20, 0x29, 0x00, 0x60]
        self.assertFalse([m for m in upload if m[:6] == sdk and m[6] in (4, 5, 6)])
        self.assertEqual(self.state()["restarts"], 0)
        self.assertFalse(any("CR grid -> Step" in m for m in self.reports()))
        self.assertTrue(any("project" in m.lower() and ("changed" in m.lower() or "queued" in m.lower())
                            for m in self.reports()))
        self.assertEqual(self.page.evaluate("window.__rig.errors"), [])


if __name__ == "__main__":
    unittest.main()
