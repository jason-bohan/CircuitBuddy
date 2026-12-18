"""A private Renode stage with the Circuit Rhythm front-panel Play switch."""
import shutil
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

MODEL = Path(__file__).resolve().parents[1] / "rhythm-renode"
sys.path.insert(0, str(MODEL))
from live_usb_bridge import DEFAULT_STAGE_DIR, LiveRhythmBridge


class PanelRhythmBridge(LiveRhythmBridge):
    def __init__(self, sd_image=None, stage_dir=DEFAULT_STAGE_DIR, **kwargs):
        super().__init__(sd_image=Path(sd_image).resolve() if sd_image else None,
                         stage_dir=stage_dir, **kwargs)
        self.source_stage = self.stage_dir
        self.panel_stage = None

    def start(self):
        if self.panel_stage:
            raise RuntimeError("The panel guest is already running.")
        self.panel_stage = TemporaryDirectory(prefix="cb-rhythm-panel-")
        try:
            self.stage_dir = Path(self.panel_stage.name)
            for source in self.source_stage.iterdir():
                if not source.is_file() or source.name in ("RhythmPanelADC.cs", "rhythm-panel.repl"):
                    continue
                destination = self.stage_dir / source.name
                try:
                    destination.symlink_to(source.resolve())
                except OSError:
                    shutil.copyfile(source, destination)
            # Renode compiles the included peripherals together. Keep the
            # binary, storage models and USB board exactly as staged.
            (self.stage_dir / "RhythmPanelADC.cs").write_text(
                (MODEL / "RhythmPanelADC.cs").read_text() + "\n" + (MODEL / "RhythmPanelKeys.cs").read_text())
            original = (self.source_stage / "rhythm-panel.repl").read_text()
            idle = "spi4Idle: Mocks.DummySPISlave @ spi4"
            if original.count(idle) != 1:
                raise RuntimeError("This board does not have the expected Rhythm SPI4 panel connector.")
            (self.stage_dir / "rhythm-panel.repl").write_text(original.replace(idle, "panelKeys: SPI.RhythmPanelKeys @ spi4"))
            return super().start()
        except Exception:
            self.close()
            raise

    def close(self):
        try:
            super().close()
        finally:
            if self.panel_stage:
                self.panel_stage.cleanup()
                self.panel_stage = None
            self.stage_dir = self.source_stage


def make_guest(sd_image=None, **kwargs):
    return PanelRhythmBridge(sd_image=sd_image, **kwargs)


def press_transport(guest, action):
    if action not in ("play", "stop"):
        raise ValueError("Expected a Play or Stop gesture.")
    # Both gestures tap the same latching transport button. The caller checks
    # the actual returned MIDI to see which transition the firmware made.
    return guest.request({"cmd": "panel_play"})["in_packets"]
