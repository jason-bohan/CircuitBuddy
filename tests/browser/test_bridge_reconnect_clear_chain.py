"""Exercise real USB Bridge project binding and Clear with simulated MIDI/card I/O."""
import json
import os
import re
import tempfile
import unittest

from test_song_simulator import running

MIDI = """() => {
  const port = name => Object.assign(new EventTarget(), {
    name, state: "connected", open: async () => {}
  });
  const fi=port("CircuitBuddy FM-1"), fo=port(fi.name);
  const ri=port("Circuit Rhythm"), ro=port(ri.name);
  const rig=window.reconnectClearRig={reads:[], toRhythm:[], toFm:[]};
  const access=Object.assign(new EventTarget(), {inputs:[fi,ri],outputs:[fo,ro],sysexEnabled:true});
  const emit=d=>ri.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(d)}));
  rig.trackOne=()=>emit([175,119,1]);
  rig.connect=connected=>{
    ro.state=connected?"connected":"disconnected";
    access.dispatchEvent(new Event("statechange"));
  };
  fo.send=d=>rig.toFm.push([...d]);
  ro.send=d=>{
    rig.toRhythm.push([...d]);
    if(d[6]!==73)return;
    const settings=new Uint8Array(27);
    settings.set([240,0,32,41,1,99,9,0,1,2,3,4,5,6,7]);
    settings[25]=4;settings[26]=247;
    emit(settings);
  };
  navigator.requestMIDIAccess=async()=>access;
}"""

# Keep the real bridge and its rack; stub only card reads below the kit layer.
# No applied-project event or live project ID is available while unplugged.
CARD = """export * from "./rhythm-sample.js?real";
export const rhythmDirectory=async(_,pack)=>pack===undefined ? [{id:4,name:"Buddy pack"}] : [];
export const rhythmProjects=async()=>[{id:0,name:"Project A"},{id:1,name:"Project B"}];
export const fetchRhythmProject=async(_,pack,slot)=>{
  window.reconnectClearRig.reads.push([pack,slot]);
  const project=new Uint8Array(0x29484), encoder=new TextEncoder();
  project.set(encoder.encode("RUSE"));
  project.set(encoder.encode(slot===0?"Project A":"Project B"),16);
  return project;
};"""


def slots(pitch):
    return [None, None, {"type": 4, "patch": [50, 20, 0, 0, 80, 52, 96, 24, 0, 64],
                         "phrase": {"version": 1, "bars": 1, "chords": {}, "automation": {},
                                    "notes": {"0": {"pitch": pitch, "velocity": 100, "gate": 12}}}}]


@unittest.skipUnless(os.getenv("CB_BROWSER_BRIDGE_CLEAR_TEST"), "Enable USB Bridge Chromium tests")
class BridgeReconnectClearChain(unittest.TestCase):
    def test_reconnect_stays_unbound_until_follow_then_clear_and_undo_only_b(self):
        from playwright.sync_api import expect, sync_playwright

        with (
            tempfile.TemporaryDirectory() as card,
            running(card) as url,
            sync_playwright() as pw,
            pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                               executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser,
        ):
            page = browser.new_page(viewport={"width": 390, "height": 820})
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.add_init_script(f"""({MIDI})();
              localStorage.setItem("CircuitBuddy.Slots.4.0",JSON.stringify({json.dumps(slots(60))}));
              localStorage.setItem("CircuitBuddy.Slots.4.1",JSON.stringify({json.dumps(slots(72))}));
            """)
            page.route(re.compile(r".*/rhythm-sample\.js$"), lambda route: route.fulfill(
                content_type="application/javascript", body=CARD))
            page.goto(url + "/rhythm-samples.html?track-two=off")
            page.get_by_role("button", name="Connect FM-1 bridge").click()
            badge = page.locator("#followBadge")
            clear = page.get_by_role("button", name="Clear Buddy patterns")
            full = page.get_by_role("button", name="Full clear Buddy project")
            undo = page.get_by_role("button", name="Undo clear")
            hint = page.locator("#projectClearHint")
            binding = page.locator("#kitProject")

            def draft(project):
                return page.evaluate("key=>localStorage.getItem(key)", f"CircuitBuddy.Slots.4.{project}")

            a_before = draft(0)
            page.get_by_text("Rhythm kit · up to eight tracks", exact=True).click()
            expect(binding.locator("option")).to_have_count(3)
            expect(binding).to_have_value("")
            expect(page.get_by_role("button", name="Follow drum waveforms")).to_be_disabled()
            binding.select_option("0")
            page.get_by_role("button", name="Follow drum waveforms").click()
            expect(badge).to_have_text("Following Pack 5 · Project 1")
            expect(clear).to_be_enabled()

            page.evaluate("reconnectClearRig.connect(false)")
            expect(page.locator("#bridgeLinkWarning")).to_contain_text("Circuit Rhythm disconnected")
            expect(clear).to_be_disabled()
            # Rhythm applies B while unplugged. Its settings reply on reconnect
            # is still pack 4; do not inject a false project reply.
            page.evaluate("reconnectClearRig.connect(true)")
            expect(page.locator("#bridgeLinkWarning")).to_be_hidden()
            expect(page.locator("#status")).to_contain_text("Rhythm reconnected")
            expect(badge).to_contain_text("Not following")
            expect(clear).to_be_disabled()
            expect(full).to_be_disabled()
            expect(undo).to_be_hidden()
            expect(hint).to_contain_text("Follow a Rhythm project")
            page.evaluate("reconnectClearRig.trackOne()")
            self.assertEqual(page.evaluate("reconnectClearRig.reads"), [[4, 0]])
            self.assertEqual(draft(0), a_before)

            expect(binding.locator("option")).to_have_count(3)
            expect(binding).to_have_value("")
            expect(page.get_by_role("button", name="Follow drum waveforms")).to_be_disabled()
            binding.select_option("1")
            page.get_by_role("button", name="Follow drum waveforms").click()
            expect(badge).to_have_text("Following Pack 5 · Project 2")
            expect(clear).to_be_enabled()
            b_before = draft(1)
            midi_before = page.evaluate("reconnectClearRig.toRhythm.length")
            clear.click()
            expect(undo).to_be_enabled()
            self.assertEqual(json.loads(draft(1))[2]["phrase"]["notes"], {})
            self.assertEqual(draft(0), a_before)
            undo.click()
            self.assertEqual(json.loads(draft(1))[2]["phrase"], json.loads(b_before)[2]["phrase"])
            self.assertEqual(draft(0), a_before)
            self.assertEqual(page.evaluate("reconnectClearRig.toRhythm.length"), midi_before)
            self.assertEqual(page.evaluate("reconnectClearRig.reads"), [[4, 0], [4, 1]])
            self.assertEqual(errors, [])
