"""Don't infer the active project from a saved directory or a late USB reply."""
import os
import threading
import unittest
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer

MIDI = """
(() => {
 const port=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
 const fi=port("CircuitBuddy FM-1"),fo=port(fi.name),ri=port("Circuit Rhythm"),ro=port(ri.name);
 const access=Object.assign(new EventTarget(),{inputs:[fi,ri],outputs:[fo,ro],sysexEnabled:true});
 const rig=window.followFixture={pack:4,reads:[],requests:[],held:false,
   project(slot){ri.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from([207,slot])}));},
   transport(status){ri.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from([status])}));},
   connect(online){ro.state=online?"connected":"disconnected";access.dispatchEvent(new Event("statechange"));}
 };
 fo.send=()=>{};
 ro.send=d=>{
   if(d[6]!==73)return;
   const settings=new Uint8Array(27);
   settings.set([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7]);
   settings[25]=rig.pack;settings[26]=247;
   ri.dispatchEvent(new MessageEvent("midimessage",{data:settings}));
 };
 navigator.requestMIDIAccess=async()=>access;
})();
"""

CARD = """
export * from "./rhythm-sample.js?real";
export const rhythmDirectory=async(_,pack)=>pack===undefined?[{id:4,name:"Pack 5"},{id:5,name:"Pack 6"}]:[];
export const rhythmProjects=async(_,id)=>{
 const rig=window.followFixture;
 rig.requests.push(id);
 if(rig.held){rig.held=false;await new Promise(resolve=>{rig.release=resolve;});rig.lateReturned=true;}
 return id===4?[{id:0,name:"Saved A"},{id:1,name:"Saved B"}]:[{id:2,name:"Saved C"}];
};
export const fetchRhythmProject=async(_,pack,slot)=>{
 window.followFixture.reads.push([pack,slot]);
 const project=new Uint8Array(0x29484),encoder=new TextEncoder();
 project.set(encoder.encode("RUSE"));project.set(encoder.encode("Saved C"),16);
 return project;
};
"""


@unittest.skipUnless(os.getenv("CB_BROWSER_BRIDGE_CLEAR_TEST"), "opt-in Chromium bridge test")
class BridgeManualFollow(unittest.TestCase):
    def test_unknown_project_needs_selection_and_stale_results_cannot_return(self):
        from playwright.sync_api import expect, sync_playwright

        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                ) as browser:
                    page = browser.new_page()
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.add_init_script(MIDI)
                    page.route("**/rhythm-sample.js", lambda route: route.fulfill(
                        content_type="application/javascript", body=CARD))
                    page.goto(f"http://127.0.0.1:{server.server_port}/rhythm-samples.html?track-two=off")
                    page.get_by_role("button", name="Connect FM-1 bridge").click()
                    panel = page.locator("#kitPanel > summary")
                    project = page.locator("#kitProject")
                    follow = page.get_by_role("button", name="Follow drum waveforms")
                    panel.click()
                    expect(project.locator("option")).to_contain_text(
                        ["Choose current project", "Saved A", "Saved B"])
                    expect(project).to_have_value("")
                    expect(follow).to_be_disabled()
                    self.assertEqual(page.evaluate("followFixture.reads"), [])

                    panel.click()
                    page.evaluate("followFixture.held=true")
                    panel.click()
                    page.wait_for_function("Boolean(followFixture.release)")
                    page.evaluate("followFixture.connect(false)")
                    expect(follow).to_be_disabled()
                    expect(project.locator("option")).to_have_count(0)
                    page.evaluate("followFixture.pack=5; followFixture.connect(true)")
                    expect(project.locator("option")).to_contain_text(["Choose current project", "Saved C"])
                    page.evaluate("followFixture.release()")
                    page.wait_for_function("followFixture.lateReturned")
                    expect(project.locator("option")).to_contain_text(["Choose current project", "Saved C"])
                    expect(project).to_have_value("")
                    expect(follow).to_be_disabled()
                    self.assertEqual(page.evaluate("followFixture.reads"), [])
                    project.select_option("2")
                    expect(follow).to_be_enabled()
                    requests_before = page.evaluate("followFixture.requests.length")
                    page.evaluate("followFixture.transport(250); followFixture.project(64+2)")
                    expect(follow).to_be_disabled()
                    self.assertEqual(page.evaluate("followFixture.reads"), [])
                    self.assertEqual(page.evaluate("followFixture.requests.length"), requests_before)
                    page.evaluate("followFixture.transport(252); followFixture.project(2)")
                    expect(project.locator("option")).to_contain_text(["Choose current project", "Saved C"])
                    expect(project).to_have_value("")
                    expect(follow).to_be_disabled()
                    self.assertEqual(page.evaluate("followFixture.reads"), [])

                    # An applied event must also invalidate an in-flight directory result.
                    panel.click()
                    page.evaluate("followFixture.held=true; followFixture.lateReturned=false")
                    panel.click()
                    page.wait_for_function("followFixture.held===false")
                    page.evaluate("followFixture.pack=4; followFixture.project(1)")
                    expect(project.locator("option")).to_contain_text(["Choose current project", "Saved A", "Saved B"])
                    page.evaluate("followFixture.release()")
                    page.wait_for_function("followFixture.lateReturned")
                    expect(project.locator("option")).to_contain_text(["Choose current project", "Saved A", "Saved B"])
                    expect(project).to_have_value("")
                    expect(follow).to_be_disabled()
                    self.assertEqual(page.evaluate("followFixture.reads"), [])
                    project.select_option("1")
                    follow.click()
                    expect(page.locator("#followBadge")).to_have_text("Following Pack 5 · Project 2")
                    self.assertEqual(page.evaluate("followFixture.reads"), [[4, 1]])
                    self.assertEqual(errors, [])
            finally:
                server.shutdown()
                thread.join(timeout=2)
