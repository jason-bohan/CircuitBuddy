"""Stock Mixer mute pads in the browser Rhythm simulator (contract row STK-05), in Chromium.

    CB_BROWSER_RHYTHM_MIXER_TEST=1 python -m unittest discover -s tests/browser -p test_rhythm_mixer_mute_audio.py

With Mixer open, the top row's eight pads mute tracks 1-8: lit in the track colour while the
track plays, unlit when muted (docs/PAD_STYLE.md). The other rows do nothing. A pad press
neither auditions nor selects a track, and a muted track schedules no hits while playing.
"""
import os
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class QuietServer(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


PROBE = "\nwindow.mixProbe={rig,get tracks(){return tracks},get tr(){return tr},get steps(){return steps}};"
STATE = """() => {
  const pads=[...document.querySelectorAll('#grid .pad')];
  return {
    open: document.querySelector('#panelMixer').open,
    mixer: pads.map(p => p.dataset.mixer || '-'),
    lit: pads.map(p => p.classList.contains('on')),
    pending: pads.map(p => p.dataset.mutePending || '-'),
    pressed: pads.slice(0, 8).map(p => p.getAttribute('aria-pressed')),
    rows: [...document.querySelector('#mixerMuteRows').children].map(b => b.getAttribute('aria-pressed')),
    mute: mixProbe.tracks.map(t => t.mute),
    tr: mixProbe.tr,
  };
}"""


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium simulator test")
class TestRhythmMixerMutePads(unittest.TestCase):
    def test_stock_mixer_arrows_switch_macro_pages_without_selecting_tracks(self):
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
                        route.fulfill(response=response, body=response.text() + PROBE)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.wait_for_function("!!window.mixProbe")
                    page.evaluate("""() => {
                      const rig = mixProbe.rig, set = rig.setRhythmMix.bind(rig);
                      window.mixerEdits=[];
                      rig.setRhythmMix = (lane,values) => {mixerEdits.push([lane,values]); set(lane,values);};
                    }""")
                    page.locator("#play").click()
                    page.locator("#mixerKey").click()
                    before = page.evaluate(STATE)
                    down, up = page.locator("#first"), page.locator("#second")
                    expect(page.get_by_label("Track 1 level", exact=True)).to_have_value("100")
                    expect(down).to_have_attribute("data-mixer-arrow-lit", "true")
                    expect(up).to_have_attribute("data-mixer-arrow-lit", "false")
                    down.click()
                    expect(up).to_have_attribute("data-mixer-arrow-lit", "true")
                    expect(down).to_have_attribute("data-mixer-arrow-lit", "false")
                    expect(page.locator("#panelMixer p").first).to_contain_text("Pan")
                    pan7 = page.get_by_label("Track 7 pan", exact=True)
                    expect(pan7).to_have_value("0")
                    pan7.press("End")
                    expect(pan7).to_have_value("100")
                    expect(page.get_by_label("Track 8 pan", exact=True)).to_have_value("0")
                    up.focus()
                    up.press("Enter")
                    level7 = page.get_by_label("Track 7 level", exact=True)
                    expect(level7).to_have_value("100")
                    level7.press("ArrowDown")
                    expect(level7).to_have_value("99")
                    self.assertEqual(page.evaluate("mixerEdits"), [[6,{"pan":1}], [6,{"volume":99}]])
                    after = page.evaluate(STATE)
                    for key in ("tr","mute","pressed","rows"):
                        self.assertEqual(after[key], before[key], key)
                    expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
                    page.locator("#panelMixer").get_by_role("button", name="Back to editor").click()
                    expect(down).to_have_attribute("aria-label", "Show sounds 5 to 8")
                    expect(down).not_to_have_attribute("data-mixer-arrow-lit", "true")
                    down.click()
                    self.assertEqual(page.evaluate("mixProbe.tr"), before["tr"]+4)

                    # Buddy Grid keeps its existing modifier and bank behavior.
                    page.goto(f"http://127.0.0.1:{server.server_port}/?pattern=buddy-backbeat&card=sim&keys=drums&view=kit-grid")
                    page.wait_for_function("!!window.mixProbe")
                    page.locator("#mixerKey").click()
                    expect(down).to_have_attribute("aria-label", "Show sounds 5 to 8")
                    expect(page.get_by_label("Track 1 level", exact=True)).to_have_value("100")
                    down.click()
                    expect(page.get_by_label("Track 1 level", exact=True)).to_have_value("100")
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_stock_grid_fx_mixer_navigation_mutes_and_levels(self):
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
                    page = browser.new_page(viewport={"width": 1320, "height": 1000})
                    def instrument(route):
                        response = route.fetch()
                        route.fulfill(response=response, body=response.text() + PROBE)
                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/?pattern=buddy-backbeat")
                    page.wait_for_function("!!window.mixProbe")
                    page.evaluate("""() => {
                        const rig=mixProbe.rig, drum=rig.drum.bind(rig), set=rig.setRhythmMix.bind(rig);
                        window.hits=[];window.mixerEdits=[];
                        rig.drum=(...args)=>{hits.push(args[4]);return drum(...args);};
                        rig.setRhythmMix=(lane,mix)=>{mixerEdits.push([lane,mix]);set(lane,mix);};
                    }""")
                    mixer, dialog = page.locator("#mixerKey"), page.locator("#panelMixer")
                    fx = page.locator("#fxpad")
                    before = page.evaluate("JSON.stringify(mixProbe.steps)")
                    source_track = page.evaluate("mixProbe.tr")
                    mixer.click()
                    expect(dialog).to_be_visible()
                    page.locator("#first").click()
                    page.get_by_label("Track 2 pan", exact=True).press("End")
                    # A second plain Mixer release enters Grid FX without selecting an effect.
                    mixer.hover()
                    page.mouse.down()
                    expect(dialog).to_be_visible()
                    expect(fx).to_be_hidden()
                    page.mouse.up()
                    expect(dialog).to_be_hidden()
                    expect(fx).to_be_visible()
                    pads = fx.locator("button")
                    self.assertEqual(pads.count(), 32)
                    self.assertEqual(fx.locator("button:enabled").count(), 26)
                    for i in range(8):
                        expect(pads.nth(i)).to_have_attribute("data-mixer", "playing")
                        expect(page.get_by_label(f"Track {i+1} level", exact=True)).to_have_value("100")
                    latch = fx.get_by_role("button", name="Pad 16 · Latch")
                    gater = fx.get_by_role("button", name="Pad 27 · 1/16 Gater")
                    expect(latch).to_have_attribute("aria-pressed", "false")
                    expect(gater).to_have_attribute("aria-pressed", "false")
                    latch.click(); gater.click()
                    expect(gater).to_have_attribute("aria-pressed", "true")
                    kick = pads.nth(0)
                    kick.hover();page.mouse.down()
                    expect(kick).to_have_attribute("data-mute-pending", "mute")
                    expect(kick).to_have_attribute("aria-pressed", "false")
                    page.keyboard.press("Escape");page.mouse.up()
                    expect(kick).not_to_have_attribute("data-mute-pending", "mute")
                    expect(kick).to_have_attribute("aria-pressed", "false")
                    kick.click()
                    expect(kick).to_have_attribute("aria-pressed", "true")
                    expect(kick).to_have_attribute("data-mixer", "muted")
                    expect(gater).to_have_attribute("aria-pressed", "true")
                    self.assertEqual(page.evaluate("hits"), [])
                    self.assertEqual(page.evaluate("mixProbe.tr"), source_track)
                    # Active Gater owns macros; Down reaches Level, not the previous Pan page.
                    expect(page.get_by_label("Gater Rate", exact=True)).to_be_enabled()
                    page.locator("#first").click()
                    page.get_by_label("Track 2 level", exact=True).press("ArrowDown")
                    self.assertIn([1, {"volume":99}], page.evaluate("mixerEdits"))
                    self.assertEqual(page.evaluate("JSON.stringify(mixProbe.steps)"), before)
                    page.locator("#play").click()
                    page.wait_for_function("hits.some(lane=>lane!==0)")
                    self.assertNotIn(0, page.evaluate("hits"))
                    kick.press("Enter")
                    expect(kick).to_have_attribute("aria-pressed", "false")
                    page.wait_for_function("hits.includes(0)")
                    page.locator("#play").click()
                    expect(gater).to_have_attribute("aria-pressed", "true")
                    # Leaving a held mute must cancel it; returning has the same track state.
                    kick.hover();page.mouse.down()
                    expect(kick).to_have_attribute("data-mute-pending", "mute")
                    mixer.press("Enter");page.mouse.up()
                    expect(dialog).to_be_visible()
                    expect(page.get_by_label("Track 2 level", exact=True)).to_have_value("99")
                    expect(page.locator("#grid .pad").first).to_have_attribute("aria-pressed", "false")
                    mixer.click()
                    expect(fx).to_be_visible()
                    expect(kick).to_have_attribute("aria-pressed", "false")
                    expect(gater).to_have_attribute("aria-pressed", "true")
                    latch.click()
                    expect(gater).to_have_attribute("aria-pressed", "false")
                    # Buddy Grid remains the old preview: no new mixer pads or levels.
                    page.goto(f"http://127.0.0.1:{server.server_port}/?pattern=buddy-backbeat&keys=drums&view=kit-grid")
                    mixer.press("Shift+Enter")
                    expect(fx).to_be_visible()
                    self.assertEqual(fx.locator("button:enabled").count(), 5)
                    expect(pads.first).to_be_disabled()
                    expect(page.get_by_label("Track 2 level", exact=True)).to_have_count(0)
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_stock_beat_repeat_variants_and_independent_gater_latch(self):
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
                    page = browser.new_page(viewport={"width": 1320, "height": 1000})
                    def instrument(route):
                        response = route.fetch()
                        route.fulfill(response=response, body=response.text() + PROBE)
                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/?pattern=buddy-backbeat")
                    page.wait_for_function("!!window.mixProbe")
                    page.evaluate("""() => {
                        const rig=mixProbe.rig, repeat=rig.setGridBeatRepeat.bind(rig), gate=rig.setGridGater.bind(rig);
                        const reset=rig.resetGridRepeatHistory.bind(rig);
                        window.repeats=[];window.gates=[];window.repeatResets=0;
                        rig.setGridBeatRepeat=(...args)=>{repeats.push(args);return repeat(...args);};
                        rig.setGridGater=(...args)=>{gates.push(args);return gate(...args);};
                        rig.resetGridRepeatHistory=()=>{repeatResets++;return reset();};
                    }""")
                    page.locator("#mixerKey").press("Shift+Enter")
                    fx=page.get_by_role("group",name="Grid FX demo performance pads")
                    latch=fx.get_by_role("button",name="Pad 16 · Latch")
                    gater=fx.get_by_role("button",name="Pad 27 · 1/16 Gater")
                    repeat=[fx.get_by_role("button",name=f"Pad {17+i} · {label} Beat Repeat")
                            for i,label in enumerate(["1/4","1/8","1/16","1/32","1/8T","1/16T"])]
                    for index,division in enumerate([1,2,4,8,3,6]):
                        expect(repeat[index]).to_be_enabled()
                        self.assertEqual(repeat[index].evaluate("(p) => getComputedStyle(p).getPropertyValue('--ink').trim()"), "#ee727b")
                        repeat[index].click()
                        self.assertEqual(page.evaluate("repeats.splice(0)"), [[True,division],[False,4]])
                    # The newer hold wins, and releasing it restores the previous rate.
                    repeat[0].hover();page.mouse.down()
                    expect(repeat[0]).to_have_attribute("aria-pressed","true")
                    repeat[1].press("Enter")
                    expect(repeat[0]).to_have_attribute("aria-pressed","true")
                    expect(repeat[1]).to_have_attribute("aria-pressed","false")
                    page.mouse.up()
                    self.assertEqual(page.evaluate("repeats.splice(0)"), [[True,1],[True,2],[True,1],[False,4]])
                    # Independent family latches: activating or releasing one must not republish the other.
                    latch.click();repeat[2].click();gater.click()
                    expect(repeat[2]).to_have_attribute("aria-pressed","true")
                    expect(gater).to_have_attribute("aria-pressed","true")
                    self.assertEqual(page.evaluate("repeats.splice(0)"), [[True,4]])
                    self.assertEqual(page.evaluate("gates.splice(0)"), [[True,4]])
                    repeat[4].click()
                    expect(repeat[2]).to_have_attribute("aria-pressed","false")
                    expect(repeat[4]).to_have_attribute("aria-pressed","true")
                    expect(gater).to_have_attribute("aria-pressed","true")
                    repeat[4].click()
                    expect(repeat[4]).to_have_attribute("aria-pressed","false")
                    expect(gater).to_have_attribute("aria-pressed","true")
                    self.assertEqual(page.evaluate("repeats.splice(0)"), [[True,3],[False,4]])
                    self.assertEqual(page.evaluate("gates.splice(0)"), [])
                    repeat[5].click()
                    latch.click()
                    expect(repeat[5]).to_have_attribute("aria-pressed","false")
                    expect(gater).to_have_attribute("aria-pressed","false")
                    self.assertEqual(page.evaluate("repeats.splice(0)"), [[True,6],[False,4]])
                    self.assertEqual(page.evaluate("gates.splice(0)"), [[False,4]])
                    repeat[0].hover();page.mouse.down()
                    page.locator("#sampleKey").press("Enter");page.mouse.up()
                    expect(fx).to_be_hidden()
                    page.locator("#mixerKey").press("Shift+Enter")
                    expect(repeat[0]).to_have_attribute("aria-pressed","false")
                    expect(gater).to_have_attribute("aria-pressed","false")
                    self.assertFalse(page.evaluate("mixProbe.rig.performanceBeatRepeat"))
                    # Opening/leaving FX never retires input history: project boundaries do.
                    self.assertEqual(page.evaluate("repeatResets"),0)
                    latch.click();repeat[0].click();page.locator("#save").click()
                    self.assertEqual(page.evaluate("repeatResets"),0)
                    page.locator("#load").click()
                    expect(page.locator("#status")).to_contain_text("Reloaded from this browser")
                    self.assertEqual(page.evaluate("repeatResets"),1)
                    self.assertTrue(page.evaluate("mixProbe.rig.performanceBeatRepeat"))
                    page.locator("#newClearProject").click()
                    self.assertEqual(page.evaluate("repeatResets"),2)
                    self.assertFalse(page.evaluate("mixProbe.rig.performanceBeatRepeat"))
                    page.locator("#undoClearLab").click()
                    self.assertEqual(page.evaluate("repeatResets"),3)
                    self.assertTrue(page.evaluate("mixProbe.rig.performanceBeatRepeat"))
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_stock_vinyl_variants_and_all_five_family_latch(self):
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
                    page = browser.new_page(viewport={"width": 1320, "height": 1000})
                    def instrument(route):
                        response = route.fetch()
                        route.fulfill(response=response, body=response.text() + PROBE)
                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/?pattern=buddy-backbeat")
                    page.wait_for_function("!!window.mixProbe")
                    page.locator("#mixerKey").press("Shift+Enter")
                    fx=page.get_by_role("group",name="Grid FX demo performance pads")
                    light=fx.get_by_role("button",name="Pad 31 · Light Vinyl")
                    heavy=fx.get_by_role("button",name="Pad 32 · Heavy Vinyl")
                    repeat=fx.get_by_role("button",name="Pad 17 · 1/4 Beat Repeat")
                    reverse=fx.get_by_role("button",name="Pad 23 · 1/4 Reverser")
                    gater=fx.get_by_role("button",name="Pad 27 · 1/16 Gater")
                    phaser=fx.get_by_role("button",name="Pad 29 · Light Phaser")
                    latch=fx.get_by_role("button",name="Pad 16 · Latch")
                    expect(light).to_be_enabled(timeout=1500)
                    expect(heavy).to_be_enabled()
                    self.assertEqual(light.evaluate("(p)=>getComputedStyle(p).getPropertyValue('--ink').trim()"),"#d66cdb")
                    page.evaluate("""() => {
                        const rig=mixProbe.rig;
                        window.fxCalls=[];
                        for(const name of ["setGridVinyl","setGridReverser","setGridPhaser","setGridGater","setGridBeatRepeat"]){
                          const base=rig[name].bind(rig);
                          rig[name]=(...args)=>{fxCalls.push([name,...args]);return base(...args);};
                        }
                    }""")
                    light.hover();page.mouse.down();heavy.press("Enter")
                    expect(light).to_have_attribute("aria-pressed","true")
                    page.mouse.up()
                    self.assertEqual(page.evaluate("fxCalls.splice(0)"),[
                        ["setGridVinyl",True,1],["setGridVinyl",True,2],
                        ["setGridVinyl",True,1],["setGridVinyl",False,4]])
                    latch.click();repeat.click();reverse.click();phaser.click();gater.click();light.click()
                    for pad in (repeat,reverse,phaser,gater,light):
                        expect(pad).to_have_attribute("aria-pressed","true")
                    page.evaluate("fxCalls.splice(0)")
                    heavy.click();expect(light).to_have_attribute("aria-pressed","false")
                    expect(heavy).to_have_attribute("aria-pressed","true")
                    heavy.click();expect(heavy).to_have_attribute("aria-pressed","false")
                    self.assertEqual(page.evaluate("fxCalls.splice(0)"),[
                        ["setGridVinyl",True,2],["setGridVinyl",False,4]])
                    for pad in (repeat,reverse,phaser,gater):
                        expect(pad).to_have_attribute("aria-pressed","true")
                    light.click();latch.click()
                    for pad in (repeat,reverse,phaser,gater,light,heavy):
                        expect(pad).to_have_attribute("aria-pressed","false")
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_stock_reverser_variants_and_four_family_latch(self):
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
                    page = browser.new_page(viewport={"width": 1320, "height": 1000})
                    def instrument(route):
                        response = route.fetch()
                        route.fulfill(response=response, body=response.text() + PROBE)
                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/?pattern=buddy-backbeat")
                    page.wait_for_function("!!window.mixProbe")
                    page.locator("#mixerKey").press("Shift+Enter")
                    fx=page.get_by_role("group",name="Grid FX demo performance pads")
                    slow=fx.get_by_role("button",name="Pad 23 · 1/4 Reverser")
                    fast=fx.get_by_role("button",name="Pad 24 · 1/16 Reverser")
                    repeat=fx.get_by_role("button",name="Pad 17 · 1/4 Beat Repeat")
                    gater=fx.get_by_role("button",name="Pad 27 · 1/16 Gater")
                    phaser=fx.get_by_role("button",name="Pad 29 · Light Phaser")
                    latch=fx.get_by_role("button",name="Pad 16 · Latch")
                    expect(slow).to_be_enabled(timeout=1500)
                    expect(fast).to_be_enabled()
                    self.assertEqual(slow.evaluate("(p)=>getComputedStyle(p).getPropertyValue('--ink').trim()"),"#e8aa4e")
                    page.evaluate("""() => {
                        const rig=mixProbe.rig;
                        window.fxCalls=[];
                        for(const name of ["setGridReverser","setGridPhaser","setGridGater","setGridBeatRepeat"]){
                          const base=rig[name].bind(rig);
                          rig[name]=(...args)=>{fxCalls.push([name,...args]);return base(...args);};
                        }
                    }""")
                    slow.hover();page.mouse.down();fast.press("Enter")
                    expect(slow).to_have_attribute("aria-pressed","true")
                    page.mouse.up()
                    self.assertEqual(page.evaluate("fxCalls.splice(0)"),[
                        ["setGridReverser",True,1],["setGridReverser",True,4],
                        ["setGridReverser",True,1],["setGridReverser",False,4]])
                    latch.click();repeat.click();phaser.click();gater.click();slow.click()
                    for pad in (repeat,phaser,gater,slow):
                        expect(pad).to_have_attribute("aria-pressed","true")
                    page.evaluate("fxCalls.splice(0)")
                    fast.click();expect(slow).to_have_attribute("aria-pressed","false")
                    expect(fast).to_have_attribute("aria-pressed","true")
                    fast.click();expect(fast).to_have_attribute("aria-pressed","false")
                    self.assertEqual(page.evaluate("fxCalls.splice(0)"),[
                        ["setGridReverser",True,4],["setGridReverser",False,4]])
                    for pad in (repeat,phaser,gater):
                        expect(pad).to_have_attribute("aria-pressed","true")
                    slow.click();latch.click()
                    for pad in (repeat,phaser,gater,slow,fast):
                        expect(pad).to_have_attribute("aria-pressed","false")
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_stock_phaser_variants_coexist_without_restarting_other_families(self):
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
                    page = browser.new_page(viewport={"width": 1320, "height": 1000})
                    def instrument(route):
                        response = route.fetch()
                        route.fulfill(response=response, body=response.text() + PROBE)
                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/?pattern=buddy-backbeat")
                    page.wait_for_function("!!window.mixProbe")
                    page.evaluate("""() => {
                        const rig=mixProbe.rig;
                        window.fxCalls=[];
                        for(const name of ["setGridPhaser","setGridGater","setGridBeatRepeat"]){
                          const base=rig[name].bind(rig);
                          rig[name]=(...args)=>{fxCalls.push([name,...args]);return base(...args);};
                        }
                    }""")
                    page.locator("#mixerKey").press("Shift+Enter")
                    fx=page.get_by_role("group",name="Grid FX demo performance pads")
                    light=fx.get_by_role("button",name="Pad 29 · Light Phaser")
                    heavy=fx.get_by_role("button",name="Pad 30 · Heavy Phaser")
                    repeat=fx.get_by_role("button",name="Pad 17 · 1/4 Beat Repeat")
                    gater=fx.get_by_role("button",name="Pad 27 · 1/16 Gater")
                    latch=fx.get_by_role("button",name="Pad 16 · Latch")
                    expect(light).to_be_enabled()
                    expect(heavy).to_be_enabled()
                    self.assertEqual(light.evaluate("(p)=>getComputedStyle(p).getPropertyValue('--ink').trim()"),"#8b7ae9")
                    light.hover();page.mouse.down();heavy.press("Enter")
                    expect(light).to_have_attribute("aria-pressed","true")
                    page.mouse.up()
                    self.assertEqual(page.evaluate("fxCalls.splice(0)"),[
                        ["setGridPhaser",True,1],["setGridPhaser",True,2],["setGridPhaser",True,1],["setGridPhaser",False,4]])
                    latch.click();repeat.click();gater.click();light.click()
                    for pad in (repeat,gater,light):
                        expect(pad).to_have_attribute("aria-pressed","true")
                    self.assertEqual(page.evaluate("fxCalls.splice(0)"),[
                        ["setGridBeatRepeat",True,1],["setGridGater",True,4],["setGridPhaser",True,1]])
                    heavy.click();expect(light).to_have_attribute("aria-pressed","false")
                    expect(heavy).to_have_attribute("aria-pressed","true")
                    expect(repeat).to_have_attribute("aria-pressed","true")
                    expect(gater).to_have_attribute("aria-pressed","true")
                    heavy.click();expect(heavy).to_have_attribute("aria-pressed","false")
                    self.assertEqual(page.evaluate("fxCalls.splice(0)"),[["setGridPhaser",True,2],["setGridPhaser",False,4]])
                    expect(repeat).to_have_attribute("aria-pressed","true")
                    expect(gater).to_have_attribute("aria-pressed","true")
                    light.click();latch.click()
                    for pad in (repeat,gater,light,heavy):
                        expect(pad).to_have_attribute("aria-pressed","false")
                    self.assertEqual(page.evaluate("fxCalls.splice(0)"),[
                        ["setGridPhaser",True,1],["setGridGater",False,4],
                        ["setGridBeatRepeat",False,4],["setGridPhaser",False,4]])
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_clear_clockwise_centers_only_the_stock_pan_macro(self):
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
                    page = browser.new_page(viewport={"width": 1280, "height": 900})

                    def instrument(route):
                        response = route.fetch()
                        route.fulfill(response=response, body=response.text() + PROBE)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.wait_for_function("!!window.mixProbe")
                    page.evaluate("""() => {
                      const rig=mixProbe.rig, set=rig.setRhythmMix.bind(rig);
                      window.mixerEdits=[];
                      rig.setRhythmMix=(lane,values)=>{mixerEdits.push([lane,values]);set(lane,values);};
                    }""")
                    page.locator("#play").click()
                    page.locator("#mixerKey").click()
                    page.locator("#first").click()
                    clear = page.locator("#clearKey")
                    pan7 = page.get_by_label("Track 7 pan", exact=True)
                    pan8 = page.get_by_label("Track 8 pan", exact=True)
                    pan7.press("End")
                    pan8.press("Home")
                    pan8.press("ArrowRight")
                    before = page.evaluate(STATE)
                    steps_before = page.evaluate("JSON.stringify(mixProbe.steps)")
                    box = clear.bounding_box()
                    page.mouse.move(box["x"] + box["width"]/2, box["y"] + box["height"]/2)
                    page.mouse.down()
                    expect(clear).to_have_attribute("aria-pressed", "true")
                    # A clockwise detent at the right stop must still center.
                    pan7.press("ArrowRight")
                    expect(pan7).to_have_value("0")
                    expect(pan7).to_have_attribute("aria-valuetext", "Center")
                    # Anticlockwise requests automation deletion; this lane has none,
                    # not a normal detent. It must not move the trim.
                    pan8.press("ArrowLeft")
                    expect(pan8).to_have_value("-99")
                    pan7.press("ArrowUp")
                    expect(pan7).to_have_value("0")
                    page.mouse.up()
                    expect(clear).to_have_attribute("aria-pressed", "false")
                    pan7.press("ArrowRight")
                    expect(pan7).to_have_value("1")
                    self.assertEqual(page.evaluate("mixerEdits"), [
                        [6, {"pan": 1}], [7, {"pan": -1}], [7, {"pan": -.99}], [6, {"pan": 0}], [6, {"pan": .01}],
                    ])

                    # Real simultaneous contacts: select Clear and turn a different
                    # knob upward; continuing the turn must not pan past center.
                    knob = pan8.locator("..").locator("i")
                    knob.scroll_into_view_if_needed()
                    cdp = page.context.new_cdp_session(page)
                    def point(locator, ident):
                        b = locator.bounding_box()
                        return {"x": b["x"]+b["width"]/2, "y": b["y"]+b["height"]/2, "id": ident}
                    held, turning = point(clear, 1), point(knob, 2)
                    def touch(kind, *points):
                        cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": list(points)})
                    touch("touchStart", held)
                    expect(clear).to_have_attribute("aria-pressed", "true")
                    touch("touchStart", held, turning)
                    touch("touchMove", held, {**turning, "y": turning["y"]+12})
                    expect(pan8).to_have_value("-99")
                    touch("touchMove", held, {**turning, "y": turning["y"]-12})
                    expect(pan8).to_have_value("0")
                    touch("touchMove", held, {**turning, "y": turning["y"]-24})
                    expect(pan8).to_have_value("0")
                    touch("touchCancel")
                    expect(clear).to_have_attribute("aria-pressed", "false")
                    pan8.press("ArrowLeft")
                    expect(pan8).to_have_value("-1")
                    expect(pan7).to_have_value("1")
                    self.assertEqual(page.evaluate("JSON.stringify(mixProbe.steps)"), steps_before)
                    after = page.evaluate(STATE)
                    for key in ("tr", "mute", "pressed", "rows"):
                        self.assertEqual(after[key], before[key], key)
                    expect(page.locator("#play")).to_have_attribute("aria-label", "Stop")
                    page.locator("#second").click()
                    expect(page.get_by_label("Track 8 level", exact=True)).to_have_value("100")
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_top_row_mutes_tracks_and_silences_them(self):
        from playwright.sync_api import sync_playwright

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
                    errors = []
                    page.on("pageerror", errors.append)

                    def instrument(route):
                        response = route.fetch()
                        route.fulfill(response=response, body=response.text() + PROBE)

                    page.route("**/lab.js", instrument)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.wait_for_function("!!window.mixProbe")
                    # Record every drum hit the rig is asked to play, by lane.
                    page.evaluate("""() => {
                      const rig = mixProbe.rig, drum = rig.drum.bind(rig);
                      window.hits = [];
                      rig.drum = (...args) => { hits.push(args[4]); return drum(...args); };
                    }""")
                    pads = page.locator("#grid .pad")
                    page.click("#mixerKey")
                    opened = page.evaluate(STATE)

                    page.evaluate("document.addEventListener('pointerdown', e => window.lastMutePointer=e.pointerId, true)")
                    pads.nth(1).hover()
                    page.mouse.down()
                    self.assertEqual(page.evaluate(STATE)["pending"][1], "mute")
                    self.assertEqual(pads.nth(1).evaluate("(p) => getComputedStyle(p).animationName"), "stock-mute-pulse")
                    pads.nth(1).dispatch_event("pointercancel", {"pointerId": page.evaluate("lastMutePointer")})
                    page.mouse.up()
                    canceled = page.evaluate(STATE)

                    page.emulate_media(reduced_motion="reduce")
                    pads.nth(0).hover()
                    page.mouse.down()             # show pending red, but keep playing
                    pending_mute = page.evaluate(STATE)
                    self.assertEqual(pads.nth(0).evaluate("(p) => getComputedStyle(p).animationName"), "none")
                    page.mouse.up()               # commit track 1 mute
                    pads.nth(13).click()          # a lower-row pad: nothing
                    page.wait_for_timeout(100)
                    muted = page.evaluate(STATE)
                    auditioned = page.evaluate("hits.length")

                    page.click("#play")
                    page.wait_for_timeout(2200)   # past one bar at the default tempo
                    while_muted = page.evaluate("hits.slice()")
                    pads.nth(0).focus()
                    page.keyboard.down("Space")   # show pending green, but stay muted
                    pending_unmute = page.evaluate(STATE)
                    page.keyboard.press("Escape")
                    page.keyboard.up("Space")
                    canceled_unmute = page.evaluate(STATE)
                    page.keyboard.down("Space")
                    page.keyboard.up("Space")     # commit unmute while playing
                    page.evaluate("hits.length = 0")
                    page.wait_for_timeout(2200)
                    after_unmute = page.evaluate("hits.slice()")
                    page.click("#play")

                    page.locator("#panelMixer").get_by_role("button", name="Back to editor").click()
                    page.wait_for_function("!document.querySelector('#grid .pad').hasAttribute('data-mixer')")
                    closed = page.evaluate(STATE)
            finally:
                server.shutdown()
                thread.join(timeout=2)

        self.assertEqual(errors, [])
        self.assertTrue(opened["open"])
        self.assertEqual(opened["mixer"], ["playing"] * 8 + ["idle"] * 24)
        self.assertEqual(opened["lit"], [True] * 8 + [False] * 24)
        self.assertEqual(opened["pressed"], ["false"] * 8)

        self.assertEqual(canceled["pending"], ["-"] * 32)
        self.assertEqual(canceled["mute"], [False] * 8)
        self.assertEqual(pending_mute["pending"], ["mute"] + ["-"] * 31)
        self.assertEqual(pending_mute["mute"], [False] * 8)
        self.assertEqual(pending_unmute["pending"], ["unmute"] + ["-"] * 31)
        self.assertEqual(pending_unmute["mute"], [True] + [False] * 7)
        self.assertEqual(canceled_unmute["pending"], ["-"] * 32)
        self.assertEqual(canceled_unmute["mute"], [True] + [False] * 7)
        self.assertEqual(muted["pending"], ["-"] * 32)
        self.assertEqual(muted["mute"], [True] + [False] * 7)
        self.assertEqual(muted["mixer"][:8], ["muted"] + ["playing"] * 7)
        self.assertEqual(muted["lit"][:8], [False] + [True] * 7, "a muted track is unlit, others stay lit")
        self.assertEqual(muted["pressed"][0], "true")
        self.assertEqual(muted["rows"], ["true"] + ["false"] * 7, "the mute list follows the pads")
        self.assertEqual(muted["mixer"][8:], ["idle"] * 24, "lower rows stay inert")
        self.assertEqual(muted["tr"], opened["tr"], "a mute pad does not select a track")
        self.assertEqual(auditioned, 0, "a mute pad does not audition")

        self.assertTrue(while_muted, "other tracks keep playing")
        self.assertNotIn(0, while_muted, "a muted track schedules no hits")
        self.assertIn(0, after_unmute, "unmuting brings its hits back")

        self.assertFalse(closed["open"])
        self.assertEqual(closed["mixer"], ["-"] * 32, "closing Mixer returns the pads to steps")
        self.assertEqual(closed["mute"], [False] * 8)


if __name__ == "__main__":
    unittest.main()
