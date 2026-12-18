"""Keep the paired-emulator result and LCD from the same run."""
from secrets import token_hex
from threading import Lock, Thread


class PacksRun:
    def __init__(self, run):
        self.run = run
        self.lock = Lock()
        self.result = {"status": "Idle"}
        self.png = None

    def start(self):
        with self.lock:
            if self.result["status"] != "Running":
                run_id = token_hex(8)
                self.png = None
                self.result = {"id": run_id, "status": "Running",
                               "detail": "Opening the FM-1 map and reading the Rhythm guest."}
                # Let the bounded run close both emulators if the Bench shuts down.
                Thread(target=self._worker, args=(run_id,), daemon=False).start()
            return dict(self.result)

    def _worker(self, run_id):
        try:
            result = dict(self.run())
            png = result.pop("png_bytes", None)
        except Exception as exc:
            result = {"status": "Failed", "detail": str(exc) or "Paired emulator run failed."}
            png = None
        with self.lock:
            self.png = png
            self.result = dict(result, id=run_id, capture=bool(png))

    def snapshot(self):
        with self.lock:
            return dict(self.result)

    def frame(self, run_id):
        with self.lock:
            return self.png if self.result.get("id") == run_id else None
