"""Chromium UI and BLE lifecycle against a synthetic GATT device (no hardware)."""
import functools
import http.server
import json
import os
import threading
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "web"
FIXTURE = r"""
(() => {
  const characteristic=new EventTarget(), device=new EventTarget();
  const fixture=window.testRig={sent:[], pending:false};
  const notify=(bytes)=>{
    const data=Uint8Array.from(bytes);
    characteristic.value=new DataView(data.buffer);
    characteristic.dispatchEvent(new Event("characteristicvaluechanged"));
  };
  fixture.frame=(seq=0,drop=0,mask=208)=>{
    // Actual BLE MIDI syntax: header+timestamp before F0 and F7.
    const frame=[240,125,70,83,54,1,0,seq&127,seq>>7,drop&127,drop>>7,1,
      10,0,0,0,0,5,1,mask&127,27,2,247];
    notify([128,129,...frame.slice(0,16)]);
    notify([128,...frame.slice(16,-1),129,247]);
  };
  characteristic.startNotifications=async()=>characteristic;
  characteristic.writeValueWithoutResponse=async bytes=>{
    fixture.sent.push(Array.from(bytes));
    if(bytes[6]===3 && fixture.sent.filter(a=>a[6]===3).length===1)queueMicrotask(()=>fixture.frame());
    if(fixture.pending)await new Promise(resolve=>{fixture.resolve=resolve;});
  };
  const service={getCharacteristic:async()=>characteristic};
  device.gatt={connected:false,connect:async()=>{device.gatt.connected=true;return device.gatt;},
    getPrimaryService:async()=>service,
    disconnect(){device.gatt.connected=false;device.dispatchEvent(new Event("gattserverdisconnected"));}};
  fixture.disconnect=()=>device.gatt.disconnect();
  Object.defineProperty(navigator,"bluetooth",{value:{requestDevice:async options=>{
    if(!options.filters.some(f=>f.services.includes("03b80e5a-ede8-4b33-a751-6ce34ec4c700")))throw Error("Not BLE MIDI");
    if(fixture.delay)await new Promise(resolve=>{fixture.grant=resolve;});
    return device;
  }}});
})();
"""


@unittest.skipUnless(os.getenv("CB_BROWSER_DOCK_DIAGNOSTICS_TEST") == "1", "opt-in Chromium GATT fixture")
class DockDiagnosticsBrowser(unittest.TestCase):
    def test_opt_in_capture_stop_export_and_disconnect(self):
        from playwright.sync_api import expect, sync_playwright

        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WEB))
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None
                ) as browser:
                    page = browser.new_page(accept_downloads=True)
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.add_init_script(FIXTURE)
                    page.goto(f"http://127.0.0.1:{server.server_port}/dock-diagnostics.html")
                    expect(page.locator("#start")).to_be_disabled()
                    page.locator("#connect").click()
                    expect(page.locator("#status")).to_contain_text("ready to start")
                    self.assertEqual(page.evaluate("testRig.sent"), [])
                    page.locator("#start").click()
                    expect(page.locator("#events")).to_contain_text("Buddy Play voices 0xD0")
                    page.evaluate("testRig.frame(2,3)")
                    expect(page.locator("#loss")).to_contain_text("firmware lost: 3")
                    expect(page.locator("#loss")).to_contain_text("missing frames: 1")
                    page.locator("#stop").click()
                    expect(page.locator("#status")).to_have_text("Trace stopped")
                    before = page.locator("#events").inner_text()
                    page.evaluate("testRig.frame(3,3,128)")
                    self.assertEqual(page.locator("#events").inner_text(), before)
                    with page.expect_download() as download:
                        page.locator("#download").click()
                    saved = json.loads(download.value.path().read_text())
                    self.assertEqual(saved["schema"], "circuitbuddy-dock-trace-v1")
                    self.assertEqual(saved["remoteLost"], 3)
                    self.assertEqual(saved["gaps"], 1)
                    self.assertEqual([f["frame"] for f in saved["frames"]], [0, 2])
                    page.evaluate("testRig.disconnect()")
                    expect(page.locator("#connect")).to_be_enabled()
                    expect(page.locator("#download")).to_be_enabled()
                    self.assertTrue(all(a[6] in (3, 4) for a in page.evaluate("testRig.sent")))
                    self.assertEqual(errors, [])
            finally:
                server.shutdown()
                worker.join()
