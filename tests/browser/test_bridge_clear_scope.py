"""Exercise Clear through the USB Bridge page without opening physical MIDI."""
import os
import tempfile
import unittest

from test_song_simulator import running

BRIDGE_FIXTURE = """export async function connectBridge(report, _scan, _take, onKit, _recorder, options) {
  let scope=null, attached=false, undo=false;
  const actions=[];
  window.clearTest={
    actions,
    bind(pack,project,ready=true){
      scope={pack,project};attached=ready;undo=false;report("Binding updated");
    },
    link(state){options.onLink(state);}
  };
  onKit({
    rack:{
      statusSummary(){return {following:attached,binding:scope,track:null,
        canClear:attached,canUndoClear:undo};},
      clearProject({keepEngines}){actions.push([scope.project,keepEngines]);undo=true;},
      undoClearProject(){actions.push(["undo",scope.project]);undo=false;}
    }
  });
  options.onLink("connected");
  return ()=>{};
}"""


@unittest.skipUnless(os.getenv("CB_BROWSER_BRIDGE_CLEAR_TEST"), "Set CB_BROWSER_BRIDGE_CLEAR_TEST to run in Chromium")
class BridgeClearScope(unittest.TestCase):
    def test_unbound_follow_link_loss_and_confirmation_race(self):
        from playwright.sync_api import expect, sync_playwright

        with (
            tempfile.TemporaryDirectory() as card,
            running(card) as url,
            sync_playwright() as pw,
            pw.chromium.launch(channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                               executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser,
        ):
            page = browser.new_page(viewport={"width": 390, "height": 820})
            page.route("**/fm1-bridge.js", lambda route: route.fulfill(
                content_type="application/javascript", body=BRIDGE_FIXTURE))
            page.goto(url + "/rhythm-samples.html")
            controls = page.locator("#projectBar")
            clear = page.get_by_role("button", name="Clear Buddy patterns")
            full = page.get_by_role("button", name="Full clear Buddy project")
            undo = page.get_by_role("button", name="Undo clear")
            hint = page.locator("#projectClearHint")
            expect(controls).to_be_hidden()
            page.get_by_role("button", name="Connect FM-1 bridge").click()
            expect(controls).to_be_visible()
            expect(clear).to_be_disabled()
            expect(full).to_be_disabled()
            expect(hint).to_contain_text("Follow a Rhythm project")
            self.assertEqual(page.evaluate("clearTest.actions"), [])

            page.evaluate("clearTest.bind(4, 0)")
            expect(clear).to_be_enabled()
            expect(hint).to_contain_text("does not erase patterns on Circuit Rhythm")
            clear.click()
            self.assertEqual(page.evaluate("clearTest.actions"), [[0, True]])
            expect(undo).to_be_enabled()
            page.evaluate("clearTest.link('rhythm-disconnected')")
            expect(clear).to_be_disabled()
            expect(undo).to_be_hidden()
            expect(hint).to_contain_text("Reconnect the bridge")
            page.evaluate("clearTest.bind(4, 1, false); clearTest.link('connected')")
            expect(clear).to_be_disabled()

            page.evaluate("clearTest.bind(4, 1)")
            expect(full).to_be_enabled()
            # Synchronous confirm stub injects a binding replacement at the
            # exact point real code must recheck its originally shown scope.
            page.evaluate("""() => { window.confirm = message => {
                window.clearQuestion = message;
                clearTest.bind(4, 2);
                return true;
            }; }""")
            full.click()
            self.assertIn("Pack 5 · Project 2", page.evaluate("clearQuestion"))
            self.assertEqual(page.evaluate("clearTest.actions"), [[0, True]])
            page.evaluate("window.confirm = () => true")
            full.click()
            undo.click()
            self.assertEqual(page.evaluate("clearTest.actions"), [[0, True], [2, False], ["undo", 2]])
