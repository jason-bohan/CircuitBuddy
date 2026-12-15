"""Play the shipped pack through Buddy Play's live Web Audio graph in muted Chromium."""
import os
import tempfile
import unittest
import wave
from io import BytesIO

from test_song_simulator import running


OBSERVE_AUDIO = """
window.attacks = [];
window.releases = [];
const connect = AudioNode.prototype.connect;
AudioNode.prototype.connect = function(destination, ...rest) {
  if (destination === this.context.destination && this instanceof BiquadFilterNode) {
    const meter = this.context.createAnalyser();
    connect.call(this, meter);
    const samples = new Float32Array(meter.fftSize);
    window.peak = () => {
      meter.getFloatTimeDomainData(samples);
      return samples.reduce((largest, x) => Math.max(largest, Math.abs(x)), 0);
    };
    window.filterHz = () => this.frequency.value;
  }
  return connect.call(this, destination, ...rest);
};
const start = AudioBufferSourceNode.prototype.start, stop = AudioBufferSourceNode.prototype.stop;
AudioBufferSourceNode.prototype.start = function(time, offset) {
  attacks.push({rate:this.playbackRate.value, fraction:offset/this.buffer.duration});
  return start.call(this, time, offset);
};
AudioBufferSourceNode.prototype.stop = function(...args) {
  releases.push(args.length ? args[0]-this.context.currentTime : 0);
  return stop.apply(this, args);
};
"""


@unittest.skipUnless(os.getenv("CB_BROWSER_AFTERGLOW_TEST"), "Set CB_BROWSER_AFTERGLOW_TEST for Playwright")
class AfterglowPlayerTest(unittest.TestCase):
    def test_fm1_keys_route_only_to_the_chosen_sampler(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()
                page.add_init_script(OBSERVE_AUDIO)
                page.add_init_script("""(() => {
                  const port=(id,name)=>Object.assign(new EventTarget(),{id,name,state:"connected",
                    open:async()=>{}, sent:[],send(m){this.sent.push([...m]);}});
                  const fm=port("fm","CircuitBuddy FM-1"), cr=port("cr","Circuit Rhythm");
                  const other=port("other","Circuit Rhythm"), wrong=port("wrong","Other keyboard");
                  const map=(...ports)=>new Map(ports.map(p=>[p.id,p]));
                  const access=Object.assign(new EventTarget(),{inputs:map(fm,cr,wrong),outputs:map(cr,other,fm)});
                  window.midiRequests=[];
                  Object.defineProperty(navigator,"requestMIDIAccess",{value:async opts=>{
                    midiRequests.push(opts);return access;}});
                  window.midi={fm,cr,other,wrong,change(port,state){
                    port.state=state;access.dispatchEvent(new Event("statechange"));
                  },event(port,data){
                    port.dispatchEvent(Object.assign(new Event("midimessage"),{data:new Uint8Array(data)}));
                  }};
                })()""")
                page.goto(url + "/afterglow.html")
                expect(page.locator("#status")).to_have_text("Ready")
                page.locator(".midi summary").click()
                self.assertEqual(page.evaluate("midiRequests"), [])
                page.locator("#connectMidi").click()
                self.assertEqual(page.evaluate("midiRequests"), [{"sysex": False}])
                fm, route, out, ch = (page.locator(s) for s in ("#midiInput", "#midiRoute", "#midiOutput", "#midiChannel"))
                self.assertEqual(fm.locator("option").all_text_contents(), ["Choose FM-1 input", "CircuitBuddy FM-1"])
                self.assertEqual(page.evaluate("midi.event(midi.fm,[158,60,104]);attacks.length"), 0)
                page.locator("#preset").select_option(label="Round Bass")
                expect(page.locator("#status")).to_have_text("Ready")
                fm.select_option("fm")
                page.evaluate("midi.event(midi.fm,[158,60,104])")
                page.wait_for_function("window.peak && peak() > .001")
                page.evaluate("midi.event(midi.fm,[142,60,0]);midi.event(midi.fm,[158,72,104])")
                self.assertEqual(page.evaluate("attacks.map(a => a.rate)"), [1, 2])
                expect(page.get_by_role("button", name="C2", exact=True)).to_have_attribute("aria-pressed", "false")
                expect(page.get_by_role("button", name="C3", exact=True)).to_have_attribute("aria-pressed", "true")
                self.assertEqual(page.evaluate("midi.cr.sent"), [])
                route.select_option("rhythm")
                self.assertGreaterEqual(len(page.evaluate("releases")), 1)
                page.evaluate("midi.event(midi.fm,[158,61,107])")
                self.assertEqual(page.evaluate("midi.cr.sent"), [])
                out.select_option("cr")
                self.assertEqual(ch.input_value(), "1")
                page.evaluate("""() => {
                    for(const packet of [[248],[250],[240,125,247],[190,22,56],[144,60,90],
                                          [148,62,100],[174,60,96],[158,20,64],[158,104,64]])
                      midi.event(midi.fm,packet);
                    midi.event(midi.wrong,[158,64,70]);
                    midi.event(midi.cr,[158,65,73]);
                    midi.event(midi.fm,[158,62,109]);
                }""")
                self.assertEqual(page.evaluate("midi.cr.sent"), [[144,62,109]])
                self.assertEqual(page.evaluate("attacks.length"), 2)
                ch.select_option("10")
                self.assertEqual(page.evaluate("midi.cr.sent.at(-1)"), [128,62,0])
                page.evaluate("midi.event(midi.fm,[158,66,79]);midi.event(midi.fm,[158,66,0]);midi.event(midi.fm,[158,71,88])")
                out.select_option("other")
                self.assertEqual(page.evaluate("midi.cr.sent.slice(-4)"),
                                 [[153,66,79],[137,66,0],[153,71,88],[137,71,0]])
                page.evaluate("midi.event(midi.fm,[158,70,89]);midi.change(midi.other,'disconnected')")
                self.assertEqual(page.evaluate("midi.other.sent"), [[153,70,89]])
                page.evaluate("midi.change(midi.other,'connected');midi.event(midi.fm,[158,64,56])")
                self.assertEqual(page.evaluate("midi.other.sent"), [[153,70,89],[137,70,0]])
                out.select_option("cr")
                page.evaluate("midi.event(midi.fm,[158,72,78]);midi.change(midi.fm,'disconnected')")
                self.assertEqual(page.evaluate("midi.cr.sent.slice(-2)"), [[153,72,78],[137,72,0]])
                page.evaluate("midi.change(midi.fm,'connected')")
                fm.select_option("fm")
                page.evaluate("midi.event(midi.fm,[158,65,94]);midi.event(midi.fm,[142,65,64]);midi.event(midi.fm,[158,69,80])")
                page.locator("#connectMidi").click()
                self.assertEqual(page.evaluate("midi.cr.sent.slice(-4)"), [[153,65,94],[137,65,0],[153,69,80],[137,69,0]])
                self.assertEqual(page.evaluate("midi.fm.sent"), [])

    def test_play_pack_shape_pitches_and_release(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page(has_touch=True)
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.add_init_script(OBSERVE_AUDIO)
                page.goto(url + "/afterglow.html")
                preset, audition, status = (page.locator(s) for s in ("#preset", "#audition", "#status"))
                expect(page.get_by_role("heading", name="Buddy Play")).to_be_visible()
                expect(preset.locator("option")).to_have_count(9)
                expect(preset.locator("optgroup option")).to_have_text("Pressure Bloom")
                for slot in range(1, 9):
                    preset.select_option(str(slot))
                    expect(status).to_have_text("Ready")
                    audition.click()
                    page.wait_for_function("window.peak && peak() > .001")
                    self.assertEqual(page.evaluate("attacks.at(-1).rate"), 1)

                preset.select_option(label="Round Bass")
                expect(status).to_have_text("Ready")
                expect(page.locator("#range")).to_have_text("C2–C3")
                page.locator("#upper").click()
                page.keyboard.down("a")
                c3 = page.get_by_role("button", name="C3", exact=True)
                expect(c3).to_have_attribute("aria-pressed", "true")
                self.assertEqual(page.evaluate("attacks.at(-1).rate"), 2)
                page.keyboard.up("a")
                expect(c3).to_have_attribute("aria-pressed", "false")

                page.get_by_role("slider", name="Sample start").press("End")
                page.get_by_role("slider", name="Filter cutoff").press("Home")
                page.get_by_role("slider", name="Release time").press("End")
                audition.click()
                page.wait_for_function("filterHz() < 150")
                preset.select_option(label="Drift Pad")
                expect(status).to_have_text("Ready")
                # A genuine touch on a black key fires the sample above its root.
                page.get_by_role("button", name="C♯4", exact=True).tap()
                self.assertAlmostEqual(page.evaluate("attacks.at(-1).rate"), 2**(1/12), places=5)
                self.assertAlmostEqual(page.evaluate("attacks.at(-1).fraction"), .9)
                self.assertAlmostEqual(page.evaluate("releases.at(-1)"), 1.2, delta=.025)
                page.get_by_role("slider", name="Filter cutoff").press("End")
                page.get_by_role("slider", name="Sample start").press("Home")
                page.locator("#keys button").first.focus()
                page.keyboard.down("a")
                page.keyboard.down("d")
                expect(page.locator('#keys [aria-pressed="true"]')).to_have_count(2)
                page.wait_for_function("peak() > .001")
                page.evaluate("window.dispatchEvent(new Event('blur'))")
                expect(page.locator('#keys [aria-pressed="true"]')).to_have_count(0)
                page.wait_for_function("peak() < .00001")
                page.keyboard.up("a")
                page.keyboard.up("d")
                self.assertEqual(errors, [])

    def test_local_wav_and_invalid_file_keep_pack_playable(self):
        from playwright.sync_api import expect, sync_playwright

        output = BytesIO()
        with wave.open(output, "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", "PCM"))
            wav.writeframes((b"\xe0\x2e" * 16 + b"\x20\xd1" * 16) * 350)
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page(viewport={"width": 375, "height": 812})
                page.add_init_script(OBSERVE_AUDIO)
                page.goto(url + "/afterglow.html")
                status, picker = page.locator("#status"), page.locator("#preset")
                expect(status).to_have_text("Ready")
                requests = []
                page.on("request", lambda request: requests.append(request.url))
                file = page.get_by_label("Open a local WAV")
                file.set_input_files(dict(name="My bounce.wav", mimeType="audio/wav", buffer=output.getvalue()))
                expect(picker).to_have_value("local")
                expect(picker.locator("option:checked")).to_have_text("My bounce.wav · Local WAV")
                expect(page.locator("#sampleInfo")).to_contain_text("Root C4")
                expect(picker.locator("option")).to_have_count(10)
                page.locator("#keys button").first.focus()
                page.keyboard.down("s")
                page.wait_for_function("window.peak && peak() > .01")
                self.assertAlmostEqual(page.evaluate("attacks.at(-1).rate"), 2**(2/12), places=5)
                page.keyboard.up("s")
                file.set_input_files(dict(name="Broken.wav", mimeType="audio/wav", buffer=b"RIFF"))
                expect(status).to_contain_text("Could not open WAV")
                expect(picker).to_have_value("local")
                self.assertEqual(requests, [])
                picker.select_option(label="Velvet Keys")
                expect(status).to_have_text("Ready")
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
