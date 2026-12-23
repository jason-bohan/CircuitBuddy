"""Silent Rhythm pack switches must invalidate and refresh the USB Bridge kit picker."""
import json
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
 const emit=d=>ri.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(d)}));
 const settingsFrame=(pack,terminator=247)=>{
   const d=new Uint8Array(27);
   d.set([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7]);
   d[25]=pack;d[26]=terminator;
   return d;
 };
 const rig=window.packChangeRig={pack:4,reads:[],requests:[],toRhythm:[],
   holdProjects:false,holdProjectRead:false,lateProjectsReturned:false,
   emitSettings(pack=rig.pack,terminator=247){emit(settingsFrame(pack,terminator));},
   enterKit(){emit([175,93,0]);emit([175,119,1]);},
   transport(status){emit([status]);},
 };
 fo.send=()=>{};
 ro.send=d=>{
   rig.toRhythm.push([...d]);
   if(d[6]===73)emit(settingsFrame(rig.pack));
 };
 navigator.requestMIDIAccess=async()=>access;
})();
"""

CARD = """
export * from "./rhythm-sample.js?real";
export const rhythmDirectory=async(_,pack)=>pack===undefined
  ? [{id:4,name:"Pack 5"},{id:5,name:"Pack 6"}]
  : [{id:0,name:pack===4?"Pack 5 kick":"Pack 6 kick"}];
export const rhythmProjects=async(_,id)=>{
 const rig=window.packChangeRig;
 rig.requests.push(id);
 if(rig.holdProjects){
   rig.holdProjects=false;
   await new Promise(resolve=>{rig.releaseProjects=resolve;});
   rig.lateProjectsReturned=true;
 }
 return id===4?[{id:0,name:"Saved A"},{id:1,name:"Saved B"}]:[{id:2,name:"Saved C"}];
};
export const fetchRhythmProject=async(_,pack,slot)=>{
 const rig=window.packChangeRig;
 rig.reads.push([pack,slot]);
 if(rig.holdProjectRead){
   rig.holdProjectRead=false;
   await new Promise(resolve=>{rig.releaseProjectRead=resolve;});
 }
 const project=new Uint8Array(0x29484),encoder=new TextEncoder();
 project.set(encoder.encode("RUSE"));
 project.set(encoder.encode(pack===4?(slot===0?"Saved A":"Saved B"):"Saved C"),16);
 return project;
};
export const fetchRhythmSample=async()=>{
 const wav=new Uint8Array(44+64),v=new DataView(wav.buffer),e=new TextEncoder();
 wav.set(e.encode("RIFF"),0);v.setUint32(4,wav.length-8,true);wav.set(e.encode("WAVEfmt "),8);
 v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);
 v.setUint32(24,48000,true);v.setUint32(28,96000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);
 wav.set(e.encode("data"),36);v.setUint32(40,64,true);
 return wav;
};
"""


def sample_slots(pitch):
    return [None, None, {"type": 4, "patch": [50, 20, 0, 0, 80, 52, 96, 24, 0, 64],
                         "phrase": {"version": 1, "bars": 1, "chords": {}, "automation": {},
                                    "notes": {"0": {"pitch": pitch, "velocity": 100, "gate": 12}}}}]


@unittest.skipUnless(os.getenv("CB_BROWSER_BRIDGE_CLEAR_TEST"), "opt-in Chromium bridge test")
class BridgePackChange(unittest.TestCase):
    def test_pack_changes_invalidate_and_refresh_kit_picker_without_program_change(self):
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
                    draft_a = json.dumps(sample_slots(60))
                    draft_c = json.dumps(sample_slots(72))
                    page.add_init_script(f"""{MIDI}
                      localStorage.setItem("CircuitBuddy.Slots.4.0",{json.dumps(draft_a)});
                      localStorage.setItem("CircuitBuddy.Slots.5.2",{json.dumps(draft_c)});
                    """)
                    page.route("**/rhythm-sample.js", lambda route: route.fulfill(
                        content_type="application/javascript", body=CARD))
                    page.goto(f"http://127.0.0.1:{server.server_port}/rhythm-samples.html?track-two=off")
                    page.get_by_role("button", name="Connect FM-1 bridge").click()
                    expect(page.get_by_role("button", name="Disconnect bridge")).to_be_visible()

                    panel = page.locator("#kitPanel > summary")
                    pack_select = page.locator("#kitPack")
                    project_select = page.locator("#kitProject")
                    follow = page.get_by_role("button", name="Follow drum waveforms")
                    badge = page.locator("#followBadge")
                    status = page.locator("#status")
                    clear = page.get_by_role("button", name="Clear Buddy patterns")

                    # 1. Open kit picker on Pack 5, follow Saved A, then silently switch to Pack 6
                    #    and enter Kit on the Rhythm. The picker must refresh to Pack 6 with nothing selected.
                    panel.click()
                    expect(pack_select).to_have_value("4")
                    expect(project_select.locator("option")).to_contain_text(
                        ["Choose current project", "Saved A", "Saved B"])
                    project_select.select_option("0")
                    follow.click()
                    expect(badge).to_have_text("Following Pack 5 · Project 1")
                    expect(clear).to_be_enabled()

                    page.evaluate("packChangeRig.pack=5; packChangeRig.enterKit()")
                    expect(badge).to_contain_text("Not following")
                    expect(clear).to_be_disabled()
                    expect(status).to_contain_text("Rhythm pack changed")
                    expect(pack_select).to_have_value("5")
                    expect(project_select.locator("option")).to_contain_text(
                        ["Choose current project", "Saved C"])
                    expect(project_select).to_have_value("")
                    expect(follow).to_be_disabled()
                    self.assertEqual(page.evaluate('localStorage.getItem("CircuitBuddy.Slots.4.0")'), draft_a)

                    # Follow Saved C in Pack 6.
                    project_select.select_option("2")
                    follow.click()
                    expect(badge).to_have_text("Following Pack 6 · Project 3")
                    expect(clear).to_be_enabled()

                    # 2. Partial or malformed Settings packets outside kitEntry must not drop the binding
                    #    or invalidate the picker.
                    page.evaluate("packChangeRig.emitSettings(4, 0)")
                    page.evaluate("packChangeRig.emitSettings(127, 247)")
                    expect(badge).to_have_text("Following Pack 6 · Project 3")
                    expect(pack_select).to_have_value("5")
                    expect(project_select).to_have_value("2")
                    expect(clear).to_be_enabled()

                    # 3. Unsolicited complete Settings for Pack 5 while playing drops binding and clears
                    #    stale Pack 6 options without reading the card; Stop then refreshes to Pack 5.
                    req_before = page.evaluate("packChangeRig.requests.length")
                    page.evaluate("packChangeRig.transport(250); packChangeRig.pack=4; packChangeRig.emitSettings(4, 247)")
                    expect(badge).to_contain_text("Not following")
                    expect(clear).to_be_disabled()
                    expect(project_select.locator("option")).to_have_count(0)
                    expect(follow).to_be_disabled()
                    self.assertEqual(page.evaluate("packChangeRig.requests.length"), req_before)

                    page.evaluate("packChangeRig.transport(252)")
                    expect(pack_select).to_have_value("4")
                    expect(project_select.locator("option")).to_contain_text(
                        ["Choose current project", "Saved A", "Saved B"])
                    expect(project_select).to_have_value("")
                    expect(follow).to_be_disabled()

                    # 4. Unbound: select Saved A in Pack 5, silently switch Rhythm to Pack 6, and click
                    #    Follow. The mismatch must not re-enable stale Pack 5; picker refreshes to Pack 6.
                    reads_before = page.evaluate("packChangeRig.reads.length")
                    project_select.select_option("0")
                    expect(follow).to_be_enabled()
                    page.evaluate("packChangeRig.pack=5")
                    follow.click()
                    expect(status).to_contain_text("Open the saved project's pack on the Rhythm.")
                    expect(badge).to_contain_text("Not following")
                    expect(pack_select).to_have_value("5")
                    expect(project_select.locator("option")).to_contain_text(
                        ["Choose current project", "Saved C"])
                    expect(project_select).to_have_value("")
                    expect(follow).to_be_disabled()
                    self.assertEqual(page.evaluate("packChangeRig.reads.length"), reads_before)

                    # 5. Unbound: pack switches mid-read during Follow. Refused, drafts preserved,
                    #    and picker refreshes to Pack 5 without re-enabling Pack 6.
                    project_select.select_option("2")
                    page.evaluate("packChangeRig.holdProjectRead=true")
                    follow.click()
                    page.wait_for_function("Boolean(packChangeRig.releaseProjectRead)")
                    page.evaluate("packChangeRig.pack=4; packChangeRig.releaseProjectRead()")
                    expect(status).to_contain_text("Rhythm pack changed")
                    expect(badge).to_contain_text("Not following")
                    expect(pack_select).to_have_value("4")
                    expect(project_select.locator("option")).to_contain_text(
                        ["Choose current project", "Saved A", "Saved B"])
                    expect(project_select).to_have_value("")
                    expect(follow).to_be_disabled()
                    self.assertEqual(page.evaluate('localStorage.getItem("CircuitBuddy.Slots.5.2")'), draft_c)

                    # 6. Unbound: unsolicited Settings for Pack 6 while Pack 5 project listing is in-flight
                    #    discards the late Pack 5 reply and shows Pack 6 instead.
                    panel.click()  # close
                    page.evaluate("packChangeRig.holdProjects=true; packChangeRig.lateProjectsReturned=false")
                    panel.click()  # reopen while Pack 5 is active
                    page.wait_for_function("Boolean(packChangeRig.releaseProjects)")
                    page.evaluate("packChangeRig.pack=5; packChangeRig.emitSettings(5, 247)")
                    expect(pack_select).to_have_value("5")
                    expect(project_select.locator("option")).to_contain_text(
                        ["Choose current project", "Saved C"])
                    page.evaluate("packChangeRig.releaseProjects()")
                    page.wait_for_function("packChangeRig.lateProjectsReturned")
                    expect(pack_select).to_have_value("5")
                    expect(project_select.locator("option")).to_contain_text(
                        ["Choose current project", "Saved C"])
                    expect(project_select).to_have_value("")
                    expect(follow).to_be_disabled()

                    # Only read-only Rhythm queries (Settings 73, engine status 16/11, hosted arp status) went to Rhythm.
                    unexpected = page.evaluate(
                        "packChangeRig.toRhythm.filter(d=>!(d[0]===240 && (d[6]===73 || (d[6]===16 && (d[7]===11 || d[7]===8)))))")
                    self.assertEqual(unexpected, [])
                    self.assertEqual(errors, [])
            finally:
                server.shutdown()
                thread.join(timeout=2)


if __name__ == "__main__":
    unittest.main()
