"""Play the Rings page through Chromium's actual audio graph with a muted speaker."""
import os
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from song_simulator import server_for


@unittest.skipUnless(os.environ.get("CB_BROWSER_RINGS_TEST"), "Set CB_BROWSER_RINGS_TEST for Playwright")
class RingsPanel(unittest.TestCase):
    def test_keys_backbeat_midi_and_stop(self):
        from playwright.sync_api import sync_playwright
        with tempfile.TemporaryDirectory() as card, server_for(card, 0) as server, ExitStack() as cleanup, sync_playwright() as pw:
            thread=threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            cleanup.callback(thread.join)
            cleanup.callback(server.shutdown)
            browser = pw.chromium.launch(channel=os.environ.get("CB_BROWSER_CHANNEL") or None,
                args=["--mute-audio", "--autoplay-policy=no-user-gesture-required"])
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.add_init_script("""(() => {
                const connect = AudioNode.prototype.connect;
                AudioNode.prototype.connect = function(to, ...args){
                    if(to instanceof AudioDestinationNode){
                        window.mixed = this.context.createAnalyser();
                        connect.call(this, window.mixed);
                    }
                    return connect.call(this, to, ...args);
                };
                window.peak = () => {
                    if(!window.mixed)return 0;
                    const wave=new Float32Array(mixed.fftSize);
                    mixed.getFloatTimeDomainData(wave);
                    return Math.max(...wave.map(Math.abs));
                };
                window.fm = {id:"fm1",state:"connected",name:"FM-1 test keys"};
                Object.defineProperty(navigator,"requestMIDIAccess",{value:async()=>({inputs:new Map([["fm1",fm]])})});
            })()""")
            page.goto(f"http://127.0.0.1:{server.server_port}/rings.html")
            self.assertIsNone(page.evaluate("window.mixed?.context.state || null"))
            # Stop while the samples are loading. Neither the queued key nor
            # the transport may start when the final file arrives.
            deferred = []
            page.route("**/rings-audio/60.wav", lambda route: deferred.append(route))
            with page.expect_request("**/rings-audio/60.wav"):
                page.locator("#play").click()
            page.keyboard.down("a")
            page.locator("#stop").click()
            page.keyboard.up("a")
            self.assertEqual(len(deferred),1)
            deferred[0].continue_()
            page.wait_for_timeout(220)
            self.assertEqual(page.locator("#play").get_attribute("aria-pressed"),"false")
            self.assertEqual(page.evaluate("peak()"),0)
            page.locator("#play").click()
            page.wait_for_function("document.querySelector('#status').textContent.includes('looping')")
            page.wait_for_function("peak() > 0.01")
            self.assertEqual(page.locator("#sequence button[aria-pressed=true]").count(),5)
            page.locator("button[aria-label='Kick step 7']").click()
            page.keyboard.down("a")
            page.keyboard.down("t")
            self.assertEqual(page.locator("#pitches").inner_text(),"C4 · F♯4")
            page.keyboard.up("a")
            page.keyboard.up("t")
            page.locator("#play").click()
            # A pluck has a tail even with both keys up and backing drums stopped.
            page.wait_for_function("peak() > 0.003")
            page.locator("#stop").click()
            page.wait_for_function("peak() < 0.00001")
            self.assertEqual(page.locator("#sequence .cursor").count(),0)
            page.locator("#midi").click()
            page.locator("#inputs").select_option("fm1")
            page.evaluate("fm.onmidimessage({data:[144,64,110]})")
            page.wait_for_function("peak() > 0.005")
            self.assertEqual(page.locator("#pitches").inner_text(),"E4")
            page.evaluate("fm.onmidimessage({data:[128,64,0]})")
            self.assertEqual(page.locator("#pitches").inner_text(),"—")
            page.locator("#stop").click()
            self.assertEqual(errors,[])
            browser.close()
