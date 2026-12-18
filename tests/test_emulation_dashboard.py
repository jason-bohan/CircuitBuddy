"""Local dashboard protocol tests; synthetic artifacts never prove a real firmware pass."""
from http.client import HTTPConnection
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

MODULE = Path(__file__).resolve().parents[1] / "tools/emulation_dashboard/dashboard.py"
REHEARSAL_MODULE = Path(__file__).resolve().parents[1] / "tools/emulation_dashboard/rehearsal.py"
spec = importlib.util.spec_from_file_location("dashboard", MODULE)
dashboard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dashboard)
rehearsal_spec = importlib.util.spec_from_file_location("rehearsal", REHEARSAL_MODULE)
rehearsal = importlib.util.module_from_spec(rehearsal_spec)
rehearsal_spec.loader.exec_module(rehearsal)


class RunSummary(unittest.TestCase):
    fm1_pass = dict.fromkeys(dashboard.FM1_CHECKS, True)
    imported = {"readiness_source": "pinned_renode_usb_capture", "pad_or_midi_ready_verified": True}

    def summarize(self, status, fm1, rhythm, with_capture):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            capture = root / "version-capture.json" if with_capture else None
            args = SimpleNamespace(runs=root, fm1_live="fm1-live", fwsc="fwsc", rhythm="rhythm",
                                   renode=None if with_capture else "renode", rhythm_capture=capture)
            runs = dashboard.Runs(args)
            target = root / "current"
            target.mkdir()
            (target / "result.json").write_text(json.dumps({
                "status": status, "checks": {"fm1": fm1, "rhythm": rhythm}
            }))
            if fm1 == self.fm1_pass:
                lcd = target / "fm1/work/lcd.ppm"
                lcd.parent.mkdir(parents=True)
                lcd.write_bytes(b"P6\n240 240\n255\n" + bytes(240 * 240 * 3))
            if rhythm == self.imported:
                saved = target / "rhythm/version-capture.json"
                saved.parent.mkdir()
                saved.write_text("{}")
            exit_code = 1 if status == "FAIL_PREFLIGHT" else 2
            with patch.object(dashboard.subprocess, "run", return_value=SimpleNamespace(returncode=exit_code)) as run:
                runs.worker("current")
            command = run.call_args.args[0]
            if with_capture:
                self.assertEqual(command[command.index("--rhythm-capture") + 1], str(capture))
                self.assertNotIn("--renode", command)
            else:
                self.assertNotIn("--rhythm-capture", command)
                self.assertIn("--renode", command)
            return runs.snapshot()

    def test_imported_rhythm_pass_survives_missing_fm1(self):
        result = self.summarize("FAIL_PREFLIGHT", {"error": "FM-1 unavailable"}, self.imported, True)
        self.assertEqual(result["status"], "Failed")
        self.assertEqual(result["fm1"]["status"], "Failed")
        self.assertEqual(result["rhythm"]["status"], "Passed")
        self.assertIn("Imported Renode", result["rhythm"]["detail"])
        self.assertIn("version-capture.json", result["files"])

    def test_both_device_checks_pass_paired_packs_stays_blocked(self):
        result = self.summarize("BLOCKED_PAIRED_PACKS", self.fm1_pass, self.imported, True)
        self.assertEqual(result["status"], "Blocked")
        self.assertEqual(result["rhythm"]["status"], "Passed")
        self.assertEqual(result["fm1"]["status"], "Passed")
        self.assertIn("renamed-slot", result["reason"])
        self.assertEqual(result["rhythm"]["evidence"], "recorded_usb_capture")
        self.assertEqual(result["pair"]["status"], "Blocked")

    def test_live_startup_without_proof_and_rejected_import(self):
        for status, report, with_capture, expected in (
            ("BLOCKED_RHYTHM_READY", {"executed_application": True}, False, "Blocked"),
            ("FAIL_PREFLIGHT", {"error": "capture rejected"}, True, "Failed"),
        ):
            with self.subTest(status=status):
                result = self.summarize(status, self.fm1_pass, report, with_capture)
                self.assertEqual(result["status"], expected)
                self.assertEqual(result["rhythm"]["status"], expected)
                self.assertNotIn("version-capture.json", result["files"])


class LocalDashboard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        folder = Path(self.tmp.name)
        self.server = dashboard.ThreadingHTTPServer(("127.0.0.1", 0), dashboard.Handler)
        self.server.runs = type("SampleRuns", (), {
            "root": folder, "state": {"status": "Idle"}, "starts": 0,
            "snapshot": lambda x: dict(x.state),
        })()
        def start():
            runner = self.server.runs
            if runner.state["status"] == "Running":
                return False
            runner.starts += 1
            runner.state = {"status": "Running", "id": "latest"}
            return True
        self.server.runs.start = start
        self.worker = Thread(target=self.server.serve_forever, daemon=True)
        self.worker.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.worker.join()
        self.tmp.cleanup()

    def request(self, url, origin=None, post=False):
        headers = {"Origin": origin} if origin else {}
        req = Request(self.base + url, method="POST" if post else "GET", headers=headers)
        try:
            response = urlopen(req, timeout=2)
        except HTTPError as error:
            response = error
        with response:
            return response.status, response.read()

    def test_requires_loopback_host_and_exact_origin(self):
        client = HTTPConnection("127.0.0.1", self.server.server_port, timeout=2)
        try:
            client.request("GET", "/", headers={"Host": "example.invalid"})
            resp = client.getresponse()
            self.assertEqual(resp.status, 403)
            resp.read()
        finally:
            client.close()
        self.assertEqual(self.request("/api/run", post=True)[0], 403)
        self.assertEqual(self.request("/api/run", "https://example.invalid", True)[0], 403)
        self.assertEqual(self.server.runs.starts, 0)

    def test_deduplicates_run_and_rejects_stale_or_unlisted_artifacts(self):
        self.assertEqual(json.loads(self.request("/api/run")[1])["status"], "Idle")
        self.assertEqual(self.request("/api/run", self.base, True)[0], 202)
        self.assertEqual(self.request("/api/run", self.base, True)[0], 409)
        self.assertEqual(self.server.runs.starts, 1)
        folder = self.server.runs.root / "latest"
        folder.mkdir()
        (folder / "runner.log").write_text("verified test log")
        (folder / "rhythm.bin").write_text("not an API artifact")
        self.assertEqual(self.request("/runs/latest/runner.log")[0], 404)
        self.server.runs.state = {"status": "Blocked", "id": "latest", "files": ["runner.log"]}
        self.assertEqual(self.request("/runs/latest/runner.log"), (200, b"verified test log"))
        self.assertEqual(self.request("/runs/older/runner.log")[0], 404)
        self.assertEqual(self.request("/runs/latest/rhythm.bin")[0], 404)

    @unittest.skipUnless(os.getenv("CB_BROWSER_EXECUTABLE"), "local Chromium executable is not configured")
    def test_browser_separates_recorded_live_and_pair_evidence(self):
        from playwright.sync_api import expect, sync_playwright
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=os.environ["CB_BROWSER_EXECUTABLE"])
            page = browser.new_page()
            page.goto(self.base)
            expect(page.locator("#live-placeholder")).to_be_visible()
            expect(page.locator("#pair-state")).to_have_text("Not run")

            # Even an aggregate pass must not turn the pair green. A verified
            # imported Rhythm reply is named as recorded, never live.
            self.server.runs.state = {
                "status": "Passed", "id": "fixture", "files": ["runner.log"],
                "rhythm": {"status": "Passed", "evidence": "recorded_usb_capture"},
            }
            expect(page.locator("#rhythm-state")).to_have_text("Recorded proof")
            expect(page.locator("#fm1-state")).to_have_text("Not verified")
            expect(page.locator("#pair-state")).to_have_text("Not run")
            expect(page.locator("#live-placeholder")).to_be_visible()
            page.get_by_text("Run report and logs", exact=True).click()
            link = page.get_by_role("link", name="Runner log")
            link.focus()
            before = link.element_handle()
            self.server.runs.state["pair"] = {"status": "Blocked", "detail": "Waiting for paired evidence."}
            expect(page.locator("#pair-state")).to_have_text("Blocked")
            self.assertTrue(before.evaluate("(node) => node.isConnected && document.activeElement === node"))
            self.server.runs.state = {"status": "Running", "id": "new"}
            expect(page.locator("#evidence-details")).to_be_hidden()
            expect(page.locator("#rhythm-state")).to_have_text("Running")
            expect(page.locator("#pair-state")).to_have_text("Not run")
            browser.close()

    @unittest.skipUnless(os.getenv("CB_BROWSER_EXECUTABLE"), "local Chromium executable is not configured")
    def test_browser_preserves_focused_evidence_across_polls(self):
        from playwright.sync_api import expect, sync_playwright
        root = self.server.runs.root
        for run in ("old", "new"):
            (root / run).mkdir()
            (root / run / "runner.log").write_text(run + " log")
        self.server.runs.state = {"status": "Blocked", "id": "old", "files": ["runner.log"]}
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=os.environ["CB_BROWSER_EXECUTABLE"])
            page = browser.new_page()
            page.goto(self.base)
            if page.locator("#evidence-details").count():
                page.locator("#evidence-details > summary").click()
            link = page.get_by_role("link", name="Runner log")
            link.focus()
            self.server.runs.state["reason"] = "Next poll arrived"
            expect(page.locator("#reason")).to_have_text("Next poll arrived")
            expect(link).to_be_focused()
            with page.expect_navigation():
                page.keyboard.press("Enter")
            self.assertTrue(page.url.endswith("/runs/old/runner.log"))
            page.go_back()
            self.server.runs.state = {"status": "Blocked", "id": "new", "files": ["runner.log"]}
            expect(page.locator("#evidence a")).to_have_attribute("href", "/runs/new/runner.log")
            page.route("**/api/run", lambda route: route.abort())
            expect(page.locator("#state")).to_have_text("Unavailable")
            expect(page.locator("#evidence a")).to_have_count(0)
            browser.close()

    def test_png_requires_exact_frame_size(self):
        ppm = self.server.runs.root / "lcd.ppm"
        ppm.write_bytes(b"P6\n240 240\n255\n" + bytes(240 * 240 * 3))
        self.assertTrue(dashboard.lcd_png(ppm).startswith(b"\x89PNG\r\n\x1a\n"))
        ppm.write_bytes(b"P6\n240 240\n255\n")
        with self.assertRaises(ValueError):
            dashboard.lcd_png(ppm)

    def test_rehearsal_routes_and_controls(self):
        fake_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
        def fake_runner(_script):
            return {
                "returncode": 0,
                "stdout": "",
                "stderr": "",
                "midi_text": "1588 ms: F0 00 20 -> USBH\n1588 ms: 29 01 63 -> USBH\n1588 ms: 49 F7 00 -> USBH\n",
                "png_bytes": fake_png,
                "probes": {"direct_connected": 1, "direct_job": 0, "cb_page": 8, "direct_slot": 37, "direct_peak": 127},
            }
        self.server.rehearsal = rehearsal.RehearsalSession(runner=fake_runner)
        status, body = self.request("/api/rehearsal")
        self.assertEqual(status, 200)
        initial = json.loads(body)
        self.assertEqual(initial["mode"], "direct_usb")
        self.assertEqual(initial["current_index"], -1)
        self.assertEqual(self.request("/api/rehearsal/lcd.png")[0], 404)

        # POST without Origin is rejected with 403.
        self.assertEqual(self.request("/api/rehearsal/next_step", post=True)[0], 403)

        status, body = self.request("/api/rehearsal/next_step", self.base, True)
        self.assertEqual(status, 200)
        stepped = json.loads(body)
        self.assertEqual(stepped["current_step"]["id"], "hold_env")
        self.assertEqual(stepped["current_step"]["status"], "Passed")
        self.assertEqual(stepped["midi_trace"][0]["hex"], "F0 00 20 29 01 63 49 F7")
        self.assertEqual(self.request("/api/rehearsal/lcd.png?v=1"), (200, fake_png))

        self.assertEqual(self.request("/api/rehearsal/mode/bad_mode", self.base, True)[0], 400)
        status, body = self.request("/api/rehearsal/mode/powered_dock", self.base, True)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["mode"], "powered_dock")

        status, body = self.request("/api/rehearsal/repeat", self.base, True)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["current_step"]["id"], "hold_env")

        status, body = self.request("/api/rehearsal/reset", self.base, True)
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["current_index"], -1)
        self.assertEqual(self.request("/api/rehearsal/lcd.png")[0], 404)
        self.assertEqual(self.request("/api/rehearsal/unknown", self.base, True)[0], 404)


@unittest.skipUnless(os.getenv("CB_LIVE_FM1") and os.getenv("CB_LIVE_FWSC"),
                     "set CB_LIVE_FM1 and CB_LIVE_FWSC for actual firmware browser test")
class LiveFirmwareBrowser(unittest.TestCase):
    # SHA-256 of the real emulator RGBA pixels, not of browser UI or PNG metadata.
    HOME = "0bb2fa713a2e827e8c9f2d9e4b808a8dfce74e5c41a2c8e69c688fd1590bfda7"
    MIXER = "382ef93d32bd4a067049c49f8bbb875820b952653349d1043be24b34c1be2aa5"
    MIXER_LOWER = "90f165e1c88a88887e018d10623c63a8db64bf5dc98f6f89bc1d882de743bf64"
    LOCAL_ARP = "4300873c18b137ab1a0e062062366d9f67e25d03f9f7ef71c29176b667310006"
    CHORUS = "fe96256648a125ee077d98f3fabe8fc708f3cda565d89715cf51bcd0c948d160"

    def assert_frame(self, page, expected):
        # Wait for firmware redraw; an accepted command does not prove a visible change.
        for _ in range(60):
            # Read the image the browser itself displays, not an unrelated frame fetch.
            raw = page.locator("#live-frame").evaluate("""image => {
                if (!image.complete || image.naturalWidth !== 240) return null;
                const canvas = document.createElement('canvas');
                canvas.width = canvas.height = 240;
                const ctx = canvas.getContext('2d');
                ctx.drawImage(image, 0, 0);
                return canvas.toDataURL('image/png');
            }""")
            if raw:
                # The browser's canvas PNG can use different lossless filters.
                from io import BytesIO
                import base64
                from PIL import Image
                image = Image.open(BytesIO(base64.b64decode(raw.split(",", 1)[1]))).convert("RGBA")
                got = hashlib.sha256(image.tobytes()).hexdigest()
                if got == expected:
                    return
            page.wait_for_timeout(100)
        self.fail("The browser did not show the expected native LCD frame")

    def test_same_encoder_detent_has_native_usb_readback(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("FM1_")}
        env.update(FM1_BENCH_KEYS="1800:GLO,1900:GLO^,2400:e3:-1",
                   FM1_USB_SEND="2250:f07d43426b09f7;2800:f07d43426b09f7")
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "work").mkdir()
            log = subprocess.run(
                [os.environ["CB_LIVE_FM1"], "--fwsc", os.environ["CB_LIVE_FWSC"],
                 "--midi", "none", "--usb", "--shot", "3500", "--lcd-only"],
                cwd=folder, env=env, timeout=40, check=True,
                capture_output=True, text=True,
            )
        lines = log.stdout.splitlines() + log.stderr.splitlines()
        for sent, value in ((2250, "64"), (2800, "63")):
            position = next(i for i, line in enumerate(lines)
                            if f"{sent} ms] usb out: f0 7d 43 42 6b 09 f7" in line)
            incoming = next(line for line in lines[position + 1:] if "usb in:" in line)
            self.assertEqual(incoming.partition("usb in:")[2].split(),
                             ["f0", "7d", "43", "42", "6b", "09", *["64"] * 8, value, "f7"])

    def test_real_keys_buttons_and_encoders(self):
        from playwright.sync_api import sync_playwright, expect
        with tempfile.TemporaryDirectory() as folder:
            args = [sys.executable, str(MODULE), "--port", "0",
                    "--fm1-live", os.environ["CB_LIVE_FM1"], "--fwsc", os.environ["CB_LIVE_FWSC"],
                    "--runs", str(Path(folder) / "runs"), "--renode", folder, "--rhythm", folder]
            with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True) as server:
                try:
                    line = server.stdout.readline().strip()
                    self.assertRegex(line, r"^Open http://127\.0\.0\.1:\d+/\Z")
                    url = line.removeprefix("Open ").rstrip("/")
                    with sync_playwright() as p:
                        browser_args = {}
                        if os.getenv("CB_BROWSER_EXECUTABLE"):
                            browser_args["executable_path"] = os.environ["CB_BROWSER_EXECUTABLE"]
                        browser = p.chromium.launch(**browser_args)
                        page = browser.new_page()
                        page.goto(url)
                        glo = page.get_by_role("button", name="GLO", exact=True)
                        expect(glo).to_be_disabled()
                        page.get_by_role("button", name="Start live FM-1").click()
                        expect(glo).to_be_enabled(timeout=15000)
                        self.assert_frame(page, self.HOME)
                        expect(page.locator("#live-leds")).to_have_attribute("data-ids", "8")
                        expect(page.locator(".encoders button")).to_have_count(14)
                        expect(page.locator(".keys button")).to_have_count(27)
                        expect(page.locator(".control-strip button")).to_have_count(15)
                        # The reference WTS Home page has no Algo or preset assignment.
                        accepted = set()
                        def record(response):
                            if response.request.method == "POST" and response.ok:
                                accepted.add(response.url)
                        page.on("response", record)
                        for label, action in (("Algorithm clockwise", "algo-up"), ("Presets clockwise", "preset-up")):
                            page.get_by_role("button", name=label, exact=True).click(timeout=5000)
                            endpoint = url + "/api/fm1/" + action
                            for _ in range(40):
                                if endpoint in accepted:
                                    break
                                page.wait_for_timeout(75)
                            self.assertIn(endpoint, accepted)
                            self.assert_frame(page, self.HOME)

                        glo.click()
                        self.assert_frame(page, self.MIXER)
                        expect(page.locator("#live-leds")).to_have_attribute("data-ids", "7")
                        expect(glo).to_have_attribute("data-lit", "true")
                        page.get_by_role("button", name="K2 counterclockwise").click()
                        self.assert_frame(page, self.MIXER_LOWER)
                        page.get_by_role("button", name="K2 clockwise").click()
                        self.assert_frame(page, self.MIXER)
                        glo.click()
                        self.assert_frame(page, self.HOME)
                        page.get_by_role("button", name="ARP", exact=True).click()
                        self.assert_frame(page, self.LOCAL_ARP)
                        page.get_by_role("button", name="ARP", exact=True).click()
                        self.assert_frame(page, self.HOME)
                        page.get_by_role("button", name="FX", exact=True).click()
                        self.assert_frame(page, self.CHORUS)
                        page.get_by_role("button", name="HOME", exact=True).click()
                        self.assert_frame(page, self.HOME)
                        note_names = ("C", "C♯", "D", "D♯", "E", "F", "F♯", "G", "G♯", "A", "A♯", "B")
                        keys = page.locator(".keys button")
                        self.assertEqual(keys.all_text_contents(), [
                            note_names[n % 12] + str(n // 12 - 1) for n in range(53, 80)
                        ])
                        for key in keys.all():
                            label = key.inner_text()
                            for _ in range(30):
                                page.request.get(url + "/api/fm1/audio")
                                page.wait_for_timeout(90)
                                if page.request.get(url + "/api/fm1/audio").json()["peak"] == 0:
                                    break
                            else:
                                self.fail("The previous note had not stopped before " + label)
                            key.click(timeout=5000)
                            peak = 0
                            for _ in range(30):
                                peak = page.request.get(url + "/api/fm1/audio").json()["peak"]
                                if peak > 0:
                                    break
                                page.wait_for_timeout(50)
                            self.assertGreater(peak, 0, "native " + label + " should produce digital audio")
                        page.get_by_role("button", name="EDIT", exact=True).click()
                        self.assert_frame(page, "55a2a0d1e1ae582c82ea8fde7f2775e99cbbf555fbe77c7a1f6849eb981b9773")
                        page.get_by_role("button", name="HOME", exact=True).click()
                        self.assert_frame(page, self.HOME)
                        page.get_by_role("button", name="Pack map · HOME + EDIT", exact=True).click()
                        self.assert_frame(page, "8a3fb2cc60c04b85a1dd8ba2121007794d31a65e93346ccb41fbbc8d30f6fd00")
                        page.get_by_role("button", name="HOME", exact=True).click()
                        self.assert_frame(page, self.HOME)
                        page.get_by_role("button", name="EDIT", exact=True).click()
                        # EDIT still acts alone after the shortcut: the HOME hold isn't stuck.
                        self.assert_frame(page, "55a2a0d1e1ae582c82ea8fde7f2775e99cbbf555fbe77c7a1f6849eb981b9773")
                        self.assertEqual(page.request.post(url + "/api/fm1/sendMidi",
                                                          headers={"Origin": url}).status, 404)
                        page.get_by_role("button", name="Stop live FM-1").click()
                        expect(glo).to_be_disabled()
                        expect(page.locator("#live-frame")).to_be_hidden()
                        self.assertEqual(page.request.get(url + "/api/fm1/lcd.png").status, 409)
                        browser.close()
                finally:
                    server.terminate()
                    server.wait(timeout=10)


if __name__ == "__main__":
    unittest.main()
