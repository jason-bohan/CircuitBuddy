"""Serialize panel actions on one private guest and keep its current LCD."""
from secrets import token_hex
from threading import Lock, Thread


class PacksRun:
    def __init__(self, create_session):
        self.create_session = create_session
        self.lock = Lock()
        self.result = {"status": "Idle"}
        self.png = None
        self.session = None
        self.session_id = None
        self.worker = None
        self.closed = False

    def start(self):
        with self.lock:
            if self.closed:
                raise ValueError("The Bench is closing.")
            if self.result["status"] != "Running":
                self.session_id = token_hex(8)
                self._begin("open", "Opening the FM-1 map and reading the Rhythm guest.")
            return dict(self.result)

    def control(self, session_id, action):
        with self.lock:
            if (self.closed or not self.result.get("session_open")
                    or session_id != self.session_id or self.result["status"] == "Running"):
                raise ValueError("The pairing changed or is busy. Read the current session and try again.")
            labels = {"play": "Pressing Play.", "stop": "Pressing Stop.",
                      "refresh": "Refreshing the FM-1 Packs map.",
                      "prev_page": "Turning to the previous Packs page.",
                      "next_page": "Turning to the next Packs page.",
                      "load_backbeat": "Loading Buddy Backbeat on the Rhythm guest.",
                      "read_project": "Reading back the active Rhythm project.",
                      "verify_playback": "Verifying repeatable Rhythm playback.",
                      "close": "Closing the paired emulators."}
            if action not in labels:
                raise ValueError("Unknown paired emulator action.")
            self._begin(action, labels[action])
            return dict(self.result)

    def _begin(self, action, detail):
        run_id = token_hex(8)
        self.png = None
        self.result = {"id": run_id, "session_id": self.session_id, "status": "Running", "detail": detail}
        self.worker = Thread(target=self._operate, args=(run_id, action), daemon=False)
        self.worker.start()

    def _release(self):
        if self.session:
            try:
                self.session.close()
            finally:
                self.session = None

    def _operate(self, run_id, action):
        try:
            if action == "open":
                self._release()
                self.session = self.create_session()
                result = self.session.open()
            elif action == "close":
                self._release()
                result = {"status": "Idle", "detail": "Paired session closed."}
            elif action == "refresh":
                result = self.session.refresh()
            elif action in ("prev_page", "next_page"):
                result = self.session.turn_page("prev" if action == "prev_page" else "next")
            elif action == "load_backbeat":
                result = self.session.load_buddy_backbeat()
            elif action == "read_project":
                result = self.session.readback_project()
            elif action == "verify_playback":
                result = self.session.verify_playback()
            else:
                result = self.session.transport(action)
            result = dict(result)
            if not result.get("session_open"):
                self._release()
            png = result.pop("png_bytes", None)
        except Exception as exc:
            detail = str(exc) or "Paired emulator run failed."
            try:
                self._release()
            except Exception as cleanup:
                detail += f" Emulator shutdown also failed: {cleanup}"
            result = {"status": "Failed", "detail": detail}
            png = None
        with self.lock:
            self.png = png
            self.result = dict(result, id=run_id, session_id=self.session_id, capture=bool(png))

    def close(self):
        with self.lock:
            self.closed = True
            worker = self.worker
        if worker:
            worker.join()
        self._release()

    def snapshot(self):
        with self.lock:
            return dict(self.result)

    def frame(self, run_id):
        with self.lock:
            return self.png if self.result.get("id") == run_id else None
