#!/usr/bin/env python3
"""Loopback-only dashboard for the native-binary emulation preflight."""
import argparse
import json
from pathlib import Path
import re
import re
import secrets
import signal
import struct
import subprocess
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
from zlib import compress, crc32

ASSETS = Path(__file__).resolve().parent
FM1_CHECKS = ("mixer_frame_matches_reference", "usb_name_seen", "mixer_status_seen", "mixer_trim_seen")
READBACK = {"fm1.log": "fm1/boot.log", "rhythm.log": "rhythm/boot.log",
            "version-capture.json": "rhythm/version-capture.json",
            "runner.log": "runner.log", "result.json": "result.json"}


def lcd_png(path):
    # Convert the runner's fixed-size binary PPM capture without dependencies.
    data = path.read_bytes()
    match = re.match(rb"P6\s+240\s+240\s+255\r?\n", data)
    if not match or len(data) - match.end() != 240 * 240 * 3:
        raise ValueError("Invalid 240 × 240 LCD capture")
    return frame_png(data[match.end():], 3)


def frame_png(pix, channels):
    stride = 240 * channels
    rows = b"".join(b"\0" + pix[i:i + stride] for i in range(0, len(pix), stride))
    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", crc32(kind + payload))
    hdr = struct.pack(">2I5B", 240, 240, 8, 6 if channels == 4 else 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", hdr) + chunk(b"IDAT", compress(rows)) + chunk(b"IEND", b"")


class Runs:
    def __init__(self, args):
        self.root = args.runs
        self.command = [sys.executable, str(ASSETS / "preflight.py")]
        for key in ("fm1_live", "fwsc", "renode", "rhythm", "rhythm_capture"):
            value = getattr(args, key)
            if value is not None:
                self.command += ["--" + key.replace("_", "-"), str(value)]
        self.lock = Lock()
        self.state = {"status": "Idle"}

    def start(self):
        with self.lock:
            if self.state["status"] == "Running":
                return False
            run_id = secrets.token_hex(8)
            self.state = {"status": "Running", "id": run_id}
            Thread(target=self.worker, args=(run_id,), daemon=True).start()
            return True

    def snapshot(self):
        with self.lock:
            return dict(self.state)

    def worker(self, run_id):
        target = self.root / run_id
        result = {"id": run_id, "status": "Failed", "reason": "The preflight did not finish."}
        try:
            with tempfile.TemporaryFile() as output:
                finished = subprocess.run([*self.command, "--out", str(target)], stdout=output,
                                          stderr=subprocess.STDOUT, timeout=90)
                output.seek(0)
                target.mkdir(exist_ok=True)
                (target / "runner.log").write_bytes(output.read(65536))
            report = json.loads((target / "result.json").read_text())
            f, r = (report["checks"][name] for name in ("fm1", "rhythm"))
            fm1_passed = all(f.get(key) is True for key in FM1_CHECKS)
            rhythm_executed = r.get("executed_application") is True
            rhythm_captured = (r.get("readiness_source") == "pinned_renode_usb_capture"
                               and r.get("pad_or_midi_ready_verified") is True)
            rhythm_status = "Blocked" if rhythm_executed else "Failed"
            rhythm_detail = r.get("error") or ("Application executed. MIDI readiness not verified."
                                               if rhythm_executed else "Application execution not verified.")
            if rhythm_captured:
                rhythm_status = "Passed"
                rhythm_detail = "Imported Renode USB MIDI capture verified the Rhythm version reply."
            if fm1_passed:
                (target / "lcd.png").write_bytes(lcd_png(target / "fm1/work/lcd.ppm"))
            reason = "One or more startup checks failed. See the logs."
            run_status = "Failed"
            if finished.returncode == 2 and fm1_passed:
                if report.get("status") == "BLOCKED_RHYTHM_READY" and rhythm_executed:
                    run_status = "Blocked"
                    reason = "No verified MIDI reply from the emulated Rhythm."
                elif report.get("status") == "BLOCKED_PAIRED_PACKS" and rhythm_captured:
                    run_status = "Blocked"
                    reason = "Both device checks passed. Paired Packs still needs bridge and renamed-slot evidence."
            result.update(
                status=run_status, reason=reason,
                fm1={"status": "Passed" if fm1_passed else "Failed",
                     "detail": str(f.get("error") or ("LCD and both USB replies verified." if fm1_passed else
                                                     "LCD or USB readback did not match.")),
                     "capture": fm1_passed, "build": "82304C25", "hash": f.get("firmware_sha256")},
                rhythm={"status": rhythm_status, "detail": str(rhythm_detail),
                        "evidence": "recorded_usb_capture" if rhythm_captured else None,
                        "build": "7474", "hash": r.get("firmware_sha256")},
                pair={"status": "Blocked", "detail": "Needs a named pack and rename confirmed through the live bridge."},
                files=[name for name, path in READBACK.items() if (target / path).is_file()],
            )
        except subprocess.TimeoutExpired:
            result["reason"] = "The preflight timed out."
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            result["reason"] = "The runner did not produce valid current-run evidence. Check emulator paths and logs."
            result["files"] = [name for name, path in READBACK.items() if (target / path).is_file()]
        with self.lock:
            self.state = result


class Handler(BaseHTTPRequestHandler):
    def send(self, status, media, data):
        self.send_response(status)
        self.send_header("Content-Type", media)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def json(self, status, payload):
        self.send(status, "application/json", json.dumps(payload).encode())

    def local_host(self):
        return self.headers.get_all("Host") == [f"127.0.0.1:{self.server.server_port}"]

    def do_POST(self):
        origin = f"http://127.0.0.1:{self.server.server_port}"
        if (not self.local_host() or self.headers.get_all("Origin") != [origin]
                or self.headers.get("Content-Length", "0") != "0"
                or self.headers.get("Transfer-Encoding") is not None):
            self.json(403, {"error": "Open the dashboard at its local URL."})
        elif self.path.startswith("/api/fm1/"):
            self.live_request(self.path.removeprefix("/api/fm1/"), write=True)
        elif self.path.startswith("/api/rehearsal/"):
            self.rehearsal_request(self.path.removeprefix("/api/rehearsal/"), write=True)
        elif self.path == "/api/packs/open" or re.fullmatch(
                r"/api/packs/[0-9a-f]{16}/(play|stop|refresh|prev_page|next_page|load_backbeat|read_project|verify_playback|close)",
                self.path):
            self.packs_request(write=True)
        elif self.path != "/api/run":
            self.json(404, {"error": "Unknown route."})
        elif not self.server.runs.start():
            self.json(409, {"error": "A run is already in progress."})
        else:
            self.json(202, self.server.runs.snapshot())

    def do_GET(self):
        if not self.local_host():
            self.json(403, {"error": "Open the dashboard at its local URL."})
            return
        if self.path.startswith("/api/fm1/"):
            self.live_request(self.path.removeprefix("/api/fm1/"), write=False)
            return
        if self.path == "/api/rehearsal" or self.path.startswith("/api/rehearsal/"):
            self.rehearsal_request(self.path.removeprefix("/api/rehearsal").lstrip("/"), write=False)
            return
        if self.path == "/api/run":
            self.json(200, self.server.runs.snapshot())
            return
        if self.path.startswith("/api/packs/"):
            self.packs_request()
            return
        static = {"/": ("index.html", "text/html"), "/dashboard.js": ("dashboard.js", "text/javascript"),
                  "/dashboard.css": ("dashboard.css", "text/css")}
        if self.path in static:
            name, media = static[self.path]
            self.send(200, media + "; charset=utf-8", (ASSETS / name).read_bytes())
            return
        parts = self.path.split("/")
        current = self.server.runs.snapshot()
        if (len(parts) == 4 and parts[1] == "runs" and parts[2] == current.get("id")
                and current["status"] in ("Blocked", "Failed")):
            name = parts[3]
            folder = self.server.runs.root / parts[2]
            if name == "lcd.png" and current.get("fm1", {}).get("capture"):
                self.send(200, "image/png", (folder / name).read_bytes())
                return
            if name in current.get("files", []) and name in READBACK:
                with (folder / READBACK[name]).open("rb") as fh:
                    self.send(200, "text/plain; charset=utf-8", fh.read(65536))
                return
        self.json(404, {"error": "No current-run artifact at this address."})


    def packs_request(self, write=False):
        packs = getattr(self.server, "packs", None)
        if packs is None:
            self.json(503, {"error": "Paired emulator controls are unavailable."})
        elif write:
            try:
                if self.path == "/api/packs/open":
                    state = packs.start()
                else:
                    session_id, action = self.path.split("/")[-2:]
                    state = packs.control(session_id, action)
                self.json(202, state)
            except ValueError as exc:
                self.json(409, {"error": str(exc)})
        elif self.path == "/api/packs/status":
            self.json(200, packs.snapshot())
        elif re.fullmatch(r"/api/packs/lcd/[0-9a-f]{16}\.png", self.path):
            frame = packs.frame(self.path.split("/")[-1][:-4])
            if frame:
                self.send(200, "image/png", frame)
            else:
                self.json(404, {"error": "No FM-1 Packs capture for that run."})
        else:
            self.json(404, {"error": "Unknown paired emulator action."})

    def live_request(self, path, write):
        live = getattr(self.server, "live", None)
        if live is None:
            self.json(404, {"error": "Live controls are unavailable."})
            return
        try:
            if write and path == "start":
                live.start()
            elif write and path == "stop":
                live.stop()
            elif write and path in self.server.controls:
                live.control(path)
                self.json(200, {"accepted": True})
                return
            elif not write and re.fullmatch(r"lcd\.png(?:\?v=\d+-\d+)?", path):
                self.send(200, "image/png", frame_png(live.frame(), 4))
                return
            elif not write and path == "audio":
                self.json(200, live.audio())
                return
            elif write or path != "status":
                self.json(404, {"error": "Unknown live panel action."})
                return
            self.json(200, live.status())
        except (OSError, RuntimeError, ValueError, KeyError, TypeError):
            # Do not show local paths or continue driving a stale endpoint.
            self.json(409, {"error": ("Cannot start live FM-1. Check the reference firmware, runner, "
                                       "and optional websocket-client dependency.") if path == "start" else
                                    "No live FM-1 evidence for this request."})

    def rehearsal_request(self, path, write):
        rehearsal = getattr(self.server, "rehearsal", None)
        if rehearsal is None:
            self.json(404, {"error": "Rehearsal controls are unavailable."})
            return
        if not write and path in ("", "status"):
            self.json(200, rehearsal.snapshot())
            return
        if not write and re.fullmatch(r"lcd\.png(?:\?v=\d+)?", path):
            data = rehearsal.lcd_bytes()
            if data is None:
                self.json(404, {"error": "No rehearsal LCD capture yet."})
            else:
                self.send(200, "image/png", data)
            return
        if write and path in ("next_step", "repeat", "reset"):
            self.json(200, getattr(rehearsal, path)())
            return
        if write and (path.startswith("mode/") or path.startswith("set_mode/")):
            mode = path.split("/", 1)[1]
            try:
                self.json(200, rehearsal.set_mode(mode))
            except ValueError as exc:
                self.json(400, {"error": str(exc)})
            return
        if write and (path.startswith("runner/") or path.startswith("set_runner/")):
            runner_mode = path.split("/", 1)[1]
            try:
                self.json(200, rehearsal.set_runner_mode(runner_mode))
            except ValueError as exc:
                self.json(400, {"error": str(exc)})
            return
        self.json(404, {"error": "Unknown rehearsal action."})


def wire_live_inventory_adapter():
    """Route the live Renode Bench's bridge subprocess through pack_inventory_adapter.mjs only."""
    import paired_packs
    adapter = "tools/rhythm-renode/pack_inventory_adapter.mjs"
    launch = paired_packs._Lines
    if getattr(launch, "_live_inventory_adapter_wired", False) is True:
        return

    def _adapter_lines(cmd, cwd):
        if cmd and cmd[-1] == "tools/emulation_dashboard/paired_packs_bridge.mjs":
            cmd = [*cmd[:-1], adapter]
        return launch(cmd, cwd)

    _adapter_lines._live_inventory_adapter_wired = True
    paired_packs._Lines = _adapter_lines


def main():
    from live_fm1 import ACTIONS, LiveFM1
    from rehearsal import RehearsalSession
    from live_usb_bridge import DEFAULT_RENODE_BIN, DEFAULT_STAGE_DIR
    from packs_run import PacksRun
    from rhythm_panel_transport import make_guest, press_transport
    from rhythm_project_load import BenchPacksSession

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packs-image", type=Path, help="Disposable FAT image for the emulated Rhythm")
    for key in ("fm1-live", "fwsc", "rhythm", "runs"):
        parser.add_argument("--" + key, required=True, type=lambda p: Path(p).resolve())
    parser.add_argument("--renode", type=lambda p: Path(p).resolve(),
                        help="Renode executable for a fresh Rhythm startup probe")
    parser.add_argument("--rhythm-stage", type=lambda p: Path(p).resolve(), default=DEFAULT_STAGE_DIR,
                        help="Staged 7474 Renode directory for paired Packs sessions")
    parser.add_argument("--rhythm-capture", type=lambda p: Path(p).resolve(),
                        help="import a verified Rhythm version capture for the readiness check")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    if args.packs_image and not args.packs_image.is_file():
        parser.error("--packs-image must name a regular image file")
    if args.renode is None and args.rhythm_capture is None:
        parser.error("--renode is required without --rhythm-capture")
    args.runs.mkdir(parents=True, exist_ok=True)
    wire_live_inventory_adapter()
    renode_bin = str(args.renode) if args.renode else DEFAULT_RENODE_BIN
    def terminate(_signal, _frame):
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, terminate)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.runs = Runs(args)
        server.live = LiveFM1(args.fm1_live, args.fwsc)
        server.rehearsal = RehearsalSession()
        server.packs = PacksRun(lambda: BenchPacksSession(
            sd_image=args.packs_image,
            guest_factory=lambda sd_image=None: make_guest(
                sd_image=sd_image, stage_dir=args.rhythm_stage, renode_bin=renode_bin),
            transport_driver=press_transport))
        server.controls = frozenset(ACTIONS) | {"packs"}
        print(f"Open http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.packs.close()
            server.live.stop()
            server.rehearsal.close()


if __name__ == "__main__":
    main()
