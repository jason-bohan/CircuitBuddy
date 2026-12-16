"""Only expose explicit front-panel actions to the local dashboard."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from threading import Lock
from time import monotonic, sleep

from preflight import FM1_HASH, verify

# Pin the guest's physical order to the fm1-emu v0.6.0 remote API.
PANEL = ("oct-down", "oct-up", "fx", "scl", "env", "lfo", "edit", "glo",
         "home", "save", "arp", "seq", "play", "rec")
PITCH = ("c", "cs", "d", "ds", "e", "f", "fs", "g", "gs", "a", "as", "b")
BUTTONS = {name: index for index, name in enumerate(PANEL)}
BUTTONS.update({PITCH[midi % 12] + str(midi // 12 - 1): midi - 39 for midi in range(53, 80)})
ENCODERS = {name: index for index, name in enumerate(("sel", "algo", "k1", "k2", "k3", "k4", "preset"))}
ACTIONS = {name: ("FM1.pressButton", {"id": i, "ms": 100}) for name, i in BUTTONS.items()}
ACTIONS.update({f"{name}-{side}": ("FM1.turnEncoder", {"encoder": i, "clicks": step})
                for name, i in ENCODERS.items() for side, step in (("down", -1), ("up", 1))})
PORT = re.compile(r"remote: http://127\.0\.0\.1:(\d{1,5})\b")


class LiveFM1:
    def __init__(self, executable, firmware):
        self.executable = executable
        self.firmware = firmware
        self.lock = Lock()
        self.proc = self.ws = self.tmp = None
        self.call_id = 0
        self.generation = 0
        self.ready = False

    def start(self):
        with self.lock:
            if self.proc and self.proc.poll() is None:
                return
            self._stop()
            try:
                import websocket
            except ImportError as exc:
                raise RuntimeError("Live controls need websocket-client. See the launcher guide.") from exc
            verify(self.firmware, FM1_HASH)
            self.tmp = TemporaryDirectory(prefix="circuitbuddy-live-")
            wd = Path(self.tmp.name)
            (wd / "work").mkdir()
            path = wd / "emulator.log"
            env = {k: v for k, v in os.environ.items() if not k.startswith("FM1_")}
            try:
                with path.open("wb") as log:
                    self.proc = subprocess.Popen(
                        [self.executable, "--fwsc", self.firmware, "--midi", "none",
                         "--headless", "--remote", "0"],
                        stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                        cwd=wd, env=env,
                    )
                deadline = monotonic() + 6
                while monotonic() < deadline and self.proc.poll() is None:
                    match = PORT.search(path.read_text(errors="replace"))
                    if match:
                        self.ws = websocket.create_connection(
                            f"ws://127.0.0.1:{match[1]}", timeout=2, http_no_proxy=["127.0.0.1"])
                        self.generation += 1
                        return
                    sleep(.05)
                raise RuntimeError("The FM-1 emulator did not start its control port.")
            except RuntimeError:
                self._stop()
                raise
            except Exception as exc:
                self._stop()
                raise RuntimeError("The FM-1 control connection could not start.") from exc

    def stop(self):
        with self.lock:
            self._stop()

    def _stop(self):
        self.ready = False
        if self.ws:
            self.ws.shutdown()
            self.ws = None
        if self.proc:
            if self.proc.poll() is None:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait()
            self.proc = None
        if self.tmp:
            self.tmp.cleanup()
            self.tmp = None

    def _call(self, method, params=None):
        if not self.ws or not self.proc or self.proc.poll() is not None:
            self._stop()
            raise RuntimeError("The live FM-1 is not connected.")
        self.call_id += 1
        try:
            self.ws.send(json.dumps({"jsonrpc": "2.0", "id": self.call_id,
                                     "method": method, "params": params or {}}))
            reply = json.loads(self.ws.recv())
        except Exception as exc:
            self._stop()
            raise RuntimeError("The live FM-1 connection closed.") from exc
        if reply.get("id") != self.call_id or "result" not in reply:
            raise RuntimeError("The emulator did not complete that request.")
        return reply["result"]

    def _key_edge(self, button, down):
        try:
            self.ws.send(json.dumps({"type": "key", "id": BUTTONS[button], "down": down}))
        except Exception as exc:
            self._stop()
            raise RuntimeError("The live FM-1 connection closed during the held gesture.") from exc

    def _wait_guest(self, duration):
        start = self._call("FM1.getInfo")["uptime_ms"]
        deadline = monotonic() + 3
        while self._call("FM1.getInfo")["uptime_ms"] - start < duration:
            if monotonic() >= deadline:
                raise RuntimeError("The FM-1 did not complete the held gesture.")
            sleep(.025)

    def _open_packs(self):
        self._key_edge("home", True)
        try:
            self._wait_guest(120)
            self._call("FM1.pressButton", {"id": BUTTONS["edit"], "ms": 100})
            self._wait_guest(170)
        finally:
            # On disconnect _stop() has already discarded the guest; otherwise release.
            if self.ws is not None:
                self._key_edge("home", False)

    def control(self, action):
        with self.lock:
            if not self.ready:
                raise RuntimeError("Wait for the reference firmware to reach Home.")
            if action == "packs":
                self._open_packs()
                return
            method, params = ACTIONS[action]
            self._call(method, params)

    def status(self):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                self._stop()
                return {"state": "Stopped"}
            info = self._call("FM1.getInfo")
            if info.get("halted"):
                self._stop()
                return {"state": "Stopped"}
            revision = self._call("FM1.lcdRevision")["revision"]
            leds = self._call("FM1.getLeds")["leds"]
            # The splash paints an LCD frame before the panel accepts input.
            if revision and info.get("uptime_ms", 0) >= 1200 and len(leds) > 8 and leds[8] > .02:
                self.ready = True
            return {"state": "Live" if self.ready else "Starting", "generation": self.generation,
                    "revision": revision, "leds": leds}

    def frame(self):
        with self.lock:
            if not self.ready:
                raise RuntimeError("No live FM-1 frame is ready.")
            message = self._call("FM1.getLcd")
            raw = base64.b64decode(message["data"], validate=True)
            if (message["w"], message["h"], len(raw)) != (240, 240, 240 * 240 * 4):
                raise RuntimeError("The FM-1 returned an incomplete frame.")
            return raw

    def audio(self):
        with self.lock:
            return self._call("FM1.getAudioMetrics")
