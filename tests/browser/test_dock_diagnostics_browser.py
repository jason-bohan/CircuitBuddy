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
  fixture.frame=(seq=0,drop=0,mask=208,session=1,kind=5)=>{
    // Actual BLE MIDI syntax: header+timestamp before F0 and F7.
    const frame=[240,125,70,83,54,session&127,session>>7,seq&127,seq>>7,drop&127,drop>>7,1,
      10,0,0,0,0,kind,1,mask&127,27,2,247];
    notify([128,129,...frame.slice(0,16)]);
    notify([128,...frame.slice(16,-1),129,247]);
  };
  fixture.empty=(seq,drop=0,session=1)=>{
    const frame=[240,125,70,83,54,session&127,session>>7,seq&127,seq>>7,drop&127,drop>>7,0];
    notify([128,129,...frame,129,247]);
  };
  characteristic.startNotifications=async()=>characteristic;
  characteristic.writeValueWithoutResponse=async bytes=>{
    fixture.sent.push(Array.from(bytes));
    if(bytes[6]===3 && fixture.rejectStart){fixture.rejectStart=false;throw Error("Start write rejected");}
    if(bytes[6]===3 && fixture.sent.filter(a=>a[6]===3).length===1)queueMicrotask(()=>fixture.frame(0,0,208,fixture.initialSession??1));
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

    def test_restart_ignores_retired_session_even_across_rollover(self):
        from playwright.sync_api import expect, sync_playwright

        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WEB))
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None
                ) as browser:
                    for old, new in ((7, 8), (16383, 0)):
                        with self.subTest(old=old, new=new):
                            page = browser.new_page(accept_downloads=True)
                            errors = []
                            page.on("pageerror", lambda error: errors.append(str(error)))
                            page.clock.install()
                            page.add_init_script(FIXTURE)
                            page.goto(f"http://127.0.0.1:{server.server_port}/dock-diagnostics.html")
                            page.evaluate("(old) => testRig.initialSession=old", old)
                            page.locator("#connect").click()
                            page.locator("#start").click()
                            expect(page.locator("#loss")).to_contain_text(f"Session {old} ·")
                            page.evaluate("(s) => testRig.empty(1,0,s)", old)
                            page.locator("#stop").click()
                            expect(page.locator("#status")).to_have_text("Trace stopped")
                            with page.expect_download() as download:
                                page.locator("#download").click()
                            previous = download.value.path().read_bytes()
                            page.locator("#start").click()
                            # A fragment already queued by the old session arrives first.
                            page.evaluate("(old) => testRig.frame(1,4,128,old)", old)
                            expect(page.locator("#status")).to_contain_text("Waiting for diagnostic frames")
                            expect(page.locator("#download")).to_be_enabled()
                            expect(page.locator("#loss")).to_contain_text("Previous trace")
                            with page.expect_download() as download:
                                page.locator("#download").click()
                            self.assertEqual(download.value.path().read_bytes(), previous)
                            # First real frame is #2; account for missing frame zero and one.
                            page.evaluate("(fresh) => testRig.frame(2,0,64,fresh)", new)
                            expect(page.locator("#loss")).to_contain_text(f"Session {new} ·")
                            expect(page.locator("#loss")).not_to_contain_text("Previous trace")
                            expect(page.locator("#loss")).to_contain_text("missing frames: 2")
                            # Delayed old data must not terminate the active new capture.
                            page.evaluate("(old) => testRig.frame(3,4,128,old)", old)
                            page.evaluate("(fresh) => testRig.frame(3,0,32,fresh)", new)
                            expect(page.locator("#status")).to_contain_text("Trace active")
                            expect(page.locator("#stop")).to_be_enabled()
                            with page.expect_download() as download:
                                page.locator("#download").click()
                            saved = json.loads(download.value.path().read_text())
                            self.assertEqual(saved["session"], new)
                            self.assertEqual(saved["gaps"], 2)
                            self.assertEqual(saved["remoteLost"], 0)
                            self.assertEqual([f["frame"] for f in saved["frames"]], [2, 3])
                            self.assertTrue(all(f["session"] == new for f in saved["frames"]))
                            # A genuinely different newer session still ends capture.
                            page.evaluate("(s) => testRig.frame(0,0,16,s)", (new+1)%16384)
                            expect(page.locator("#status")).to_contain_text("New trace session")
                            expect(page.locator("#stop")).to_be_disabled()

                            # Reconnect after a firmware reboot: session numbers can
                            # restart, so old connection history must not veto it.
                            page.locator("#disconnect").click()
                            page.locator("#connect").click()
                            page.locator("#start").click()
                            page.evaluate("(s) => testRig.frame(0,0,16,s)", old)
                            expect(page.locator("#loss")).to_contain_text(f"Session {old} ·")
                            page.locator("#stop").click()
                            expect(page.locator("#status")).to_have_text("Trace stopped")
                            with page.expect_download() as download:
                                page.locator("#download").click()
                            previous = download.value.path().read_bytes()
                            page.locator("#start").click()
                            # If the stop never reached firmware, stale same-session
                            # traffic cannot keep the viewer alive indefinitely.
                            page.clock.fast_forward(4000)
                            page.evaluate("(s) => testRig.frame(1,0,16,s)", old)
                            page.clock.fast_forward(3000)
                            expect(page.locator("#status")).to_contain_text("No diagnostic frames")
                            expect(page.locator("#download")).to_be_enabled()
                            expect(page.locator("#loss")).to_contain_text("Previous trace")
                            expect(page.locator("#tail")).to_contain_text("Partial snapshot")
                            expect(page.locator("#tail")).not_to_contain_text("wait for an empty heartbeat")
                            with page.expect_download() as download:
                                page.locator("#download").click()
                            self.assertEqual(download.value.path().read_bytes(), previous)
                            expect(page.locator("#start")).to_be_enabled()
                            # A later valid empty frame zero is enough to establish a fresh capture.
                            page.locator("#start").click()
                            page.evaluate("(s) => testRig.empty(0,0,s)", new)
                            expect(page.locator("#loss")).not_to_contain_text("Previous trace")
                            with page.expect_download() as download:
                                page.locator("#download").click()
                            fresh = json.loads(download.value.path().read_text())
                            self.assertEqual(fresh["session"], new)
                            self.assertEqual([fresh[k] for k in ("gaps", "localLost", "remoteLost")], [0, 0, 0])
                            self.assertEqual(fresh["tail"], {"lastFrame": 0, "queueSeenEmpty": True})
                            self.assertEqual(len(fresh["frames"]), 1)
                            self.assertEqual(fresh["frames"][0]["events"], [])
                            self.assertEqual(errors, [])
                            page.close()
            finally:
                server.shutdown()
                worker.join()

    def test_failed_or_cancelled_start_preserves_previous_export(self):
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
                    page.add_init_script(FIXTURE)
                    page.goto(f"http://127.0.0.1:{server.server_port}/dock-diagnostics.html")
                    page.locator("#connect").click()
                    page.locator("#start").click()
                    expect(page.locator("#events")).to_contain_text("Buddy Play voices")
                    page.evaluate("testRig.frame(2,3,128); testRig.empty(3,3)")
                    page.locator("#stop").click()
                    expect(page.locator("#status")).to_have_text("Trace stopped")

                    def snapshot(previous=False):
                        sent = page.evaluate("testRig.sent")
                        with page.expect_download() as download:
                            page.locator("#download").click()
                        self.assertEqual(download.value.suggested_filename,
                                         "circuitbuddy-dock-trace-previous.json" if previous else
                                         "circuitbuddy-dock-trace.json")
                        self.assertEqual(page.evaluate("testRig.sent"), sent)
                        return download.value.path().read_bytes()

                    previous = snapshot()
                    previous_events = page.locator("#events").inner_text()
                    page.evaluate("testRig.rejectStart=true")
                    page.locator("#start").click()
                    expect(page.locator("#status")).to_contain_text("Start write rejected")

                    def retained():
                        expect(page.locator("#download")).to_be_enabled()
                        expect(page.locator("#download")).to_contain_text("previous")
                        expect(page.locator("#loss")).to_contain_text("Previous trace")
                        expect(page.locator("#tail")).to_contain_text("Queue seen empty")
                        self.assertEqual(page.locator("#events").inner_text(), previous_events)
                        self.assertEqual(snapshot(previous=True), previous)

                    retained()
                    # Reconnect and explicitly Stop before a first valid frame.
                    page.locator("#connect").click()
                    page.locator("#start").click()
                    expect(page.locator("#status")).to_contain_text("Waiting for diagnostic frames")
                    retained()
                    page.locator("#stop").click()
                    expect(page.locator("#status")).to_have_text("Trace stopped")
                    retained()
                    # Stop during an unresolved Start write retires the link. A late
                    # resolution cannot clear the evidence or start a keepalive timer.
                    page.evaluate("testRig.pending=true")
                    page.locator("#start").click()
                    expect(page.locator("#status")).to_contain_text("Waiting for diagnostic frames")
                    page.locator("#stop").click()
                    expect(page.locator("#status")).to_contain_text("Bluetooth disconnected")
                    page.evaluate("testRig.pending=false; testRig.resolve()")
                    retained()
                    # A disconnect while waiting also keeps the export intact.
                    page.locator("#connect").click()
                    page.locator("#start").click()
                    page.evaluate("testRig.disconnect()")
                    expect(page.locator("#status")).to_contain_text("disconnected")
                    retained()
                    # Reboot/reconnect may restart the firmware session number.
                    page.locator("#connect").click()
                    page.locator("#start").click()
                    page.evaluate("testRig.empty(0,0,1)")
                    expect(page.locator("#status")).to_contain_text("Trace active")
                    expect(page.locator("#loss")).not_to_contain_text("Previous trace")
                    expect(page.locator("#download")).to_have_text("Download trace JSON")
                    fresh = json.loads(snapshot())
                    self.assertEqual([fresh[k] for k in ("session", "gaps", "localLost", "remoteLost")], [1, 0, 0, 0])
                    self.assertEqual(fresh["tail"], {"lastFrame": 0, "queueSeenEmpty": True})
                    self.assertEqual(len(fresh["frames"]), 1)
                    self.assertEqual(fresh["frames"][0]["events"], [])
            finally:
                server.shutdown()
                worker.join()

    def test_stalled_writes_timeout_without_losing_capture(self):
        from playwright.sync_api import expect, sync_playwright

        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WEB))
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None
                ) as browser:
                    for stall in ("start", "renew", "stop", "watchdog-stop"):
                        with self.subTest(stall=stall):
                            page = browser.new_page(accept_downloads=True)
                            errors = []
                            page.on("pageerror", lambda error: errors.append(str(error)))
                            page.clock.install()
                            page.add_init_script(FIXTURE)
                            page.goto(f"http://127.0.0.1:{server.server_port}/dock-diagnostics.html")
                            page.locator("#connect").click()
                            page.locator("#start").click()
                            expect(page.locator("#status")).to_contain_text("Trace active")
                            page.evaluate("testRig.empty(1)")
                            if stall in ("start", "watchdog-stop"):
                                page.locator("#stop").click()
                                expect(page.locator("#status")).to_have_text("Trace stopped")

                            def snapshot():
                                with page.expect_download() as download:
                                    page.locator("#download").click()
                                return download.value.path().read_bytes()

                            before = snapshot()
                            if stall == "watchdog-stop":
                                page.locator("#start").click()
                                expect(page.locator("#status")).to_contain_text("Waiting for diagnostic frames")
                            page.evaluate("testRig.pending=true")
                            if stall == "start":
                                page.locator("#start").click()
                                expect(page.locator("#status")).to_contain_text("Waiting for diagnostic frames")
                            elif stall == "stop":
                                page.locator("#stop").click()
                            else:
                                page.clock.fast_forward(7000 if stall == "watchdog-stop" else 2000)

                            sent = page.evaluate("testRig.sent")
                            self.assertTrue(page.evaluate("typeof testRig.resolve === 'function'"))
                            self.assertEqual(sent[-1][6], 4 if stall in ("stop", "watchdog-stop") else 3)
                            # Fake clock expiry must not depend on the pending GATT promise.
                            page.clock.fast_forward(10000)
                            expect(page.locator("#status")).to_contain_text("timed out", timeout=1000)
                            expect(page.locator("#connect")).to_be_enabled()
                            self.assertEqual(page.evaluate("testRig.sent"), sent)
                            self.assertEqual(snapshot(), before)
                            if stall in ("start", "watchdog-stop"):
                                expect(page.locator("#download")).to_contain_text("previous")

                            # Late settlement belongs to the retired link, even after reconnect.
                            page.evaluate("testRig.pending=false; testRig.oldResolve=testRig.resolve")
                            page.locator("#connect").click()
                            page.locator("#start").click()
                            page.evaluate("testRig.empty(0,0,2)")
                            expect(page.locator("#status")).to_contain_text("Trace active")
                            fresh = snapshot()
                            page.evaluate("testRig.oldResolve()")
                            expect(page.locator("#status")).to_contain_text("Trace active")
                            self.assertEqual(snapshot(), fresh)
                            self.assertEqual(json.loads(fresh)["session"], 2)
                            page.locator("#stop").click()
                            expect(page.locator("#status")).to_have_text("Trace stopped")
                            self.assertEqual(errors, [])
                            page.close()
            finally:
                server.shutdown()
                worker.join()

    def test_export_distinguishes_partial_tail_from_observed_empty_queue(self):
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
                    page.clock.install()
                    page.add_init_script(FIXTURE)
                    page.goto(f"http://127.0.0.1:{server.server_port}/dock-diagnostics.html")
                    page.locator("#connect").click()
                    page.locator("#start").click()
                    expect(page.locator("#events")).to_contain_text("Buddy Play voices")
                    page.evaluate("testRig.frame(1,0,0,1,7)")
                    sent = page.evaluate("testRig.sent")

                    def snapshot():
                        with page.expect_download() as download:
                            page.locator("#download").click()
                        return json.loads(download.value.path().read_text())

                    # No observed loss, but the job result is still queued.
                    first = snapshot()
                    self.assertEqual([first[k] for k in ("gaps", "localLost", "remoteLost")], [0, 0, 0])
                    self.assertEqual([f["frame"] for f in first["frames"]], [0, 1])
                    self.assertEqual(first["tail"], {"lastFrame": 1, "queueSeenEmpty": False})
                    expect(page.locator("#tail")).to_contain_text("Partial snapshot")

                    # Receiving the terminal event is not itself proof of a drained ring.
                    page.evaluate("testRig.frame(2,0,0,1,8)")
                    self.assertEqual(snapshot()["tail"], {"lastFrame": 2, "queueSeenEmpty": False})
                    page.evaluate("testRig.empty(3)")
                    expect(page.locator("#tail")).to_contain_text("Queue seen empty")
                    drained = snapshot()
                    self.assertEqual(drained["tail"], {"lastFrame": 3, "queueSeenEmpty": True})
                    self.assertEqual(drained["frames"][-1]["events"], [])

                    # An old heartbeat cannot certify later live activity.
                    page.evaluate("testRig.frame(4,0,64)")
                    page.evaluate("testRig.empty(3)")
                    expect(page.locator("#tail")).to_contain_text("Partial snapshot")
                    page.evaluate("testRig.disconnect()")
                    expect(page.locator("#status")).to_contain_text("disconnected")
                    expect(page.locator("#tail")).to_contain_text("Partial snapshot")
                    after = snapshot()
                    self.assertEqual(after["tail"], {"lastFrame": 4, "queueSeenEmpty": False})
                    self.assertEqual([f["frame"] for f in after["frames"]], [0, 1, 2, 3, 4])
                    # Export is local-only; no poll/flush commands were introduced.
                    self.assertEqual(page.evaluate("testRig.sent"), sent)
            finally:
                server.shutdown()
                worker.join()
