"""Include the guest-independent #1231 probe fixtures in check_all."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "rhythm-renode"))


def load_tests(loader, tests, pattern):
    return loader.loadTestsFromNames(["test_native_save_trace", "test_sd_persistence_probe",
                                     "test_sd_board_attachment", "test_save_key_probe"])
