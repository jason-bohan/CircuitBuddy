"""The same computer keys reach the WTS audio path from either FM-1 panel."""
import os
import tempfile
import unittest
from test_song_simulator import running


@unittest.skipUnless(os.getenv("CB_BROWSER_FM1_TYPING_TEST"), "Set CB_BROWSER_FM1_TYPING_TEST for Chromium")
class Fm1TypingBrowser(unittest.TestCase):
    def test_embedded_and_popped_out_follow_key_press_release_and_blur(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw, \
                pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
            page = browser.new_page()
            def observe_rig(route):
                response = route.fetch()
                route.fulfill(response=response, body=response.text() + """
const originalNote = AudioRig.prototype.note, originalRelease = AudioRig.prototype.release;
window.typingTrace = [];
AudioRig.prototype.note = function(id,note,...args) {
    window.typingTrace.push(['down',id,note]);
    return originalNote.call(this,id,note,...args);
};
AudioRig.prototype.release = function(id,...args) {
    window.typingTrace.push(['up',id]);
    return originalRelease.call(this,id,...args);
};
""")

            page.route("**/audio.js", observe_rig)
            page.goto(url + "/?engine=wts")
            page.wait_for_function("window.typingTrace")
            for peer in ("dock", "pop"):
                with self.subTest(peer=peer):
                    if peer == "dock":
                        panel = page.frame_locator("#fm").locator("#panel")
                        input_page = page
                    else:
                        with page.expect_popup() as opened:
                            page.locator("#pop").click()
                        input_page = opened.value
                        panel = input_page.locator("#panel")
                    expect(panel.locator("[aria-label='White key 1']")).to_be_visible()
                    panel.focus()
                    input_page.keyboard.down("a")
                    input_page.keyboard.down("a")  # OS repeat must not retrigger
                    input_page.keyboard.down("s")
                    page.wait_for_function("""peer => {
                        const t = window.typingTrace.filter(x => x[0] === 'down' && x[1].startsWith(peer));
                        return t.length === 2 && t[0][2] === 60 && t[1][2] === 62;
                    }""", arg=peer, timeout=2500)
                    input_page.keyboard.up("s")
                    panel.evaluate("node => node.ownerDocument.defaultView.dispatchEvent(new Event('blur'))")
                    page.wait_for_function("""peer => {
                        const t = window.typingTrace;
                        return t.filter(x => x[0] === 'down' && x[1].startsWith(peer))
                            .every(([_,id]) => t.slice(t.findIndex(x => x[0] === 'down' && x[1] === id)+1)
                                  .some(x => x[0] === 'up' && x[1] === id));
                    }""",arg=peer)
                    input_page.keyboard.up("a")
                    expect(panel.locator(".lit[aria-label^='White key']")).to_have_count(0)
                    # The same C may be held with the computer key and mouse simultaneously.
                    c4 = panel.get_by_role("button", name="White key 5", exact=True)
                    box = c4.bounding_box()
                    input_page.mouse.move(box["x"] + box["width"]/2, box["y"] + box["height"]*.85)
                    input_page.mouse.down()
                    input_page.keyboard.down("a")
                    input_page.mouse.up()
                    expect(c4).to_have_class("ctl lit")
                    input_page.keyboard.up("a")
                    expect(c4).not_to_have_class("ctl lit")
                    # The panel retains typing focus after pressing its octave button.
                    panel.get_by_role("button",name="OCT+",exact=True).press("Enter")
                    panel.focus()
                    input_page.keyboard.down("a")
                    page.wait_for_function(
                        "peer => window.typingTrace.some(x => x[0] === 'down' && x[1].startsWith(peer) && x[2] === 72)",
                        arg=peer)
                    input_page.keyboard.up("a")
                    # Typing into an editable panel control should not play a note.
                    panel.evaluate("""node => {
                        const input = node.ownerDocument.createElement('input');
                        input.id = 'test-input';
                        node.after(input);
                        input.focus();
                    }""")
                    before = page.evaluate("window.typingTrace.filter(x => x[0] === 'down').length")
                    input_page.keyboard.press("a")
                    expect(panel.locator("xpath=following-sibling::input")).to_have_value("a")
                    self.assertEqual(page.evaluate("window.typingTrace.filter(x => x[0] === 'down').length"), before)


    def test_direct_panel_explains_how_to_open_the_connected_popout(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw, \
                pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None) as browser:
            page = browser.new_page()
            page.goto(url + "/fm1.html")
            expect(page.get_by_text("Panel not connected")).to_be_visible()
            reconnect = page.get_by_role("link", name="Open the CircuitBuddy pattern lab")
            expect(reconnect).to_have_attribute("href", "./")
            reconnect.click()
            expect(page.get_by_role("button", name="Pop out FM-1 ↗")).to_be_visible()
