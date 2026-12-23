"""Chromium interaction with a synthetic Arrhythmia 7474 MIDI picker, not hardware."""
import functools
import http.server
import os
import threading
import unittest
from pathlib import Path

WEB = Path(__file__).resolve().parents[2] / "web"
FIXTURE = r"""
(() => {
  const VER=[240,0,32,41,0,112], PICK=[240,0,32,41,0,96,6];
  const input=Object.assign(new EventTarget(), {name:"Circuit Rhythm",state:"connected",open:async()=>{}});
  const output={name:"Circuit Rhythm",state:"connected",open:async()=>{},send(data){
    const request=Array.from(data);
    fixture.sent.push(request);
    const current=fixture.names;
    let reply;
    if (request.join()===[...VER,247].join())
      reply=[...VER,...Array(7).fill(0),0,58,50,64,2,247];
    else if (request.join()===[...PICK,127,247].join())
      reply=[...PICK,fixture.picker?2:0,fixture.picker?4:3,0,current.length,0,1,0,247];
    else if (request.length===10 && PICK.every((v,i)=>request[i]===v) && request[7]===3 && request[9]===247)
      reply=[...PICK,3,request[8],...Array.from(current[request[8]].padEnd(12,"\0"),c=>c.charCodeAt(0)),247];
    else throw Error("Unexpected mutating command "+request);
    queueMicrotask(()=>{const e=new Event("midimessage");e.data=Uint8Array.from(reply);input.dispatchEvent(e);});
  }};
  const midi=Object.assign(new EventTarget(),{inputs:new Map([["i",input]]),outputs:new Map([["o",output]])});
  const fixture=window.fixture={
    sent:[],names:["02RAIN.MOD","08ALT.MOD","08BLUNT.MOD","32LAST.MOD","STARS.MOD"],picker:true,
    unplug(){ input.state=output.state="disconnected";midi.dispatchEvent(new Event("statechange")); },
    plug(){ input.state=output.state="connected";midi.dispatchEvent(new Event("statechange")); }
  };
  Object.defineProperty(navigator,"requestMIDIAccess",{value:async opts=>{
    if(!opts.sysex)throw Error("Missing SysEx access");
    if(fixture.delay)await new Promise((resolve,reject)=>{
      fixture.grant=resolve;fixture.deny=()=>reject(Error("Permission denied"));
    });
    return midi;
  }});
})();
"""


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MODULE_MAP_TEST") == "1", "opt-in Chromium module map test")
class RhythmModuleMapBrowser(unittest.TestCase):
    def test_map_is_read_only_and_drops_stale_names_on_disconnect_and_picker_close(self):
        from playwright.sync_api import expect, sync_playwright

        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(WEB))
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None
                ) as browser:
                    page = browser.new_page(viewport={"width": 1000, "height": 680})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.add_init_script(FIXTURE)
                    page.goto(f"http://127.0.0.1:{server.server_port}/rhythm-modules.html")
                    status = page.locator("#moduleStatus")
                    tiles = page.locator("#moduleGrid .pad")
                    names = tiles.locator(".pad-name")
                    self.assertEqual(tiles.count(), 32)
                    expect(names.nth(7)).to_have_text("Unknown")
                    self.assertEqual(page.evaluate("fixture.sent"), [])
                    # A permission prompt can outlive the page that opened it.
                    observe = page.get_by_role("button", name="Observe Rhythm")
                    page.evaluate("fixture.delay=true")
                    observe.click()
                    page.evaluate("""() => {
                        window.dispatchEvent(new PageTransitionEvent('pagehide', {persisted:true}));
                        fixture.grant();
                    }""")
                    expect(status).to_have_attribute("data-state", "disconnected", timeout=1500)
                    expect(observe).to_be_enabled()
                    self.assertEqual(page.evaluate("fixture.sent"), [])
                    observe.click()
                    page.get_by_role("button", name="Cancel").click()
                    page.evaluate("fixture.delay=false")
                    # A bridge file transaction owns this lock; observation must wait
                    # without entering a queued card or picker session.
                    page.evaluate("""() => new Promise(resolve => {
                        navigator.locks.request('circuitbuddy-rhythm-files', () =>
                            new Promise(release => { window.releaseFileLock = release; resolve(); }));
                    })""")
                    page.get_by_role("button", name="Observe Rhythm").click()
                    expect(status).to_have_attribute("data-state", "busy")
                    self.assertEqual(page.evaluate("fixture.sent"), [])
                    page.evaluate("window.releaseFileLock()")
                    expect(status).to_have_attribute("data-state", "ready")
                    # Refusing the cancelled prompt must not disconnect the new observer.
                    page.evaluate("fixture.deny()")
                    expect(status).to_have_attribute("data-state", "ready")
                    expect(names.nth(0)).to_have_text("08BLUNT.MOD")
                    expect(names.nth(1)).to_have_text("02RAIN.MOD")
                    expect(names.nth(7)).to_have_text("08ALT.MOD")
                    expect(names.nth(31)).to_have_text("32LAST.MOD")
                    expect(names.nth(9)).to_have_text("—")
                    self.assertEqual(page.locator("#moduleGrid button").count(), 0)
                    sent = page.evaluate("fixture.sent")
                    self.assertEqual(len(sent), 14)
                    page.evaluate("fixture.picker = false")
                    page.get_by_role("button", name="Refresh map").click()
                    expect(status).to_have_attribute("data-state", "open-picker")
                    expect(names.nth(7)).to_have_text("Unknown")
                    page.evaluate("fixture.picker=true; fixture.names=['09NEW.MOD']")
                    expect(status).to_have_attribute("data-state", "ready")
                    expect(names.nth(8)).to_have_text("09NEW.MOD")
                    expect(names.nth(7)).to_have_text("—")
                    page.evaluate("fixture.unplug()")
                    expect(status).to_have_attribute("data-state", "disconnected")
                    expect(names.nth(8)).to_have_text("Unknown")
                    page.evaluate("fixture.names=['03OTHER.MOD'];fixture.plug()")
                    expect(status).to_have_attribute("data-state", "ready")
                    expect(names.nth(2)).to_have_text("03OTHER.MOD")
                    page.get_by_role("button", name="Disconnect").click()
                    expect(status).to_have_attribute("data-state", "disconnected")
                    expect(names.nth(2)).to_have_text("Unknown")
                    count = page.evaluate("fixture.sent.length")
                    page.evaluate("fixture.unplug();fixture.plug()")
                    self.assertEqual(page.evaluate("fixture.sent.length"), count)
                    self.assertEqual(errors, [])
            finally:
                server.shutdown()
                worker.join(timeout=5)
