"""Exercise the Bench page and its real HTTP API with controlled USB observations."""
import os
from pathlib import Path
import sys
from threading import Thread
from types import SimpleNamespace
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "emulation_dashboard"))
import dashboard
import rehearsal


@unittest.skipUnless(os.getenv("CB_BROWSER_EXECUTABLE"), "local Chromium executable is not configured")
class BenchRecoveryBrowser(unittest.TestCase):
    def test_retry_and_reconnect_preserve_the_current_step(self):
        from playwright.sync_api import expect, sync_playwright

        attempts = []
        identities = iter([{}, {"vid": "1235", "pid": "0000"}, {"vid": "1235", "pid": "0138"}])
        refusal = bytes.fromhex("f000202901630305000000000000000000000003f7")
        packets = rehearsal._import_live_bridge().encode_midi_bytes_to_usb_packets(refusal)

        def probe(step, script):
            attempts.append(step)
            identity = {"vid": "1235", "pid": "0138"}
            connected = int(step != "hold_env")
            rounds = []
            if step == "connect_rhythm":
                identity = next(identities)
            if step == "read_disposable_pack":
                if attempts.count(step) == 1:
                    connected = 0
                else:
                    rounds = [{"rhythm_to_fm1": packets}]
            return {"returncode": 0, "enum_info": identity, "probes": {"direct_connected": connected},
                    "rounds": rounds}

        with dashboard.ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Handler) as server:
            server.runs = SimpleNamespace(snapshot=lambda: {"status": "Idle"})
            server.rehearsal = rehearsal.RehearsalSession(live_runner=probe)
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(executable_path=os.environ["CB_BROWSER_EXECUTABLE"])
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    status = page.locator("#rehearsal-step-status")
                    advance = page.locator("#rehearsal-next")
                    retry = page.locator("#rehearsal-repeat")
                    for mode in ("pc_bridge", "powered_dock", "direct_usb"):
                        button = page.locator(f'[data-rehearsal-mode="{mode}"]')
                        button.click()
                        expect(button).to_have_attribute("aria-pressed", "true")
                    page.locator('[data-rehearsal-runner="live_emulators"]').click()
                    advance.click()
                    expect(status).to_have_text("Passed")
                    advance.click()
                    for state in ("Waiting", "Wrong device"):
                        expect(status).to_have_text(state)
                        expect(advance).to_be_disabled()
                        expect(retry).to_have_text("Retry step")
                        retry.click()
                    expect(status).to_have_text("Passed")
                    advance.click()
                    expect(status).to_have_text("Disconnected")
                    retry.click()
                    expect(status).to_have_text("Blocked")
                    expect(page.locator("#rehearsal-fm1-pack")).to_have_text("—")
                    expect(advance).to_be_disabled()

                    # Losing the HTTP response must hide stale results. Reconnecting reads
                    # the server's state without implicitly repeating the pending action.
                    page.route("**/api/rehearsal/repeat", lambda route: route.abort())
                    retry.click()
                    expect(retry).to_have_text("Reconnect to Bench")
                    expect(status).to_be_hidden()
                    retry.click()
                    expect(status).to_be_visible()
                    expect(status).to_have_text("Blocked")
                    self.assertEqual(attempts, ["hold_env"] + ["connect_rhythm"] * 3
                                     + ["read_disposable_pack"] * 2)
                    browser.close()
            finally:
                server.shutdown()
                thread.join()
                server.rehearsal.close()
