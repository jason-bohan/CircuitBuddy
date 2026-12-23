"""Build and run the FM-1 hub transport's USB-queue test (firmware/hub-transport.h, #729)."""
import pathlib
import subprocess
import tempfile
import unittest


class HubTransportQueue(unittest.TestCase):
    def test_a_refused_stop_is_kept_and_sent(self):
        source = pathlib.Path(__file__).with_name("hub_transport_test.c")
        with tempfile.TemporaryDirectory() as out:
            binary = pathlib.Path(out) / "hub_transport"
            subprocess.run(["cc", "-std=c11", "-O1", "-Wall", "-Wextra", "-Werror", str(source), "-o", str(binary)],
                           check=True, timeout=30)
            subprocess.run([str(binary)], check=True, timeout=30)


if __name__ == "__main__":
    unittest.main()
