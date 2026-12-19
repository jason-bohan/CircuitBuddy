"""Directional transport evidence for the paired Packs gate."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools" / "emulation_dashboard"))
from paired_transport_probe import observe
from live_usb_bridge import encode_midi_bytes_to_usb_packets


class TransportGuest:
    def __init__(self, stop_reply=b"", drain=b"", start_reply=bytes([250]), clock_reply=bytes([248])):
        self.streams = iter([
            bytes.fromhex("f0 00 20 29 00 70 00 00 00 00 00 01 01 00 3a 32 40 02 f7"),
            start_reply, clock_reply, stop_reply, drain,
        ])

    def send_usb_midi(self, outgoing, tick_ms):
        return encode_midi_bytes_to_usb_packets(next(self.streams))

    def tick(self, ms):
        return encode_midi_bytes_to_usb_packets(next(self.streams))


class TransportProof(unittest.TestCase):
    def test_clock_after_host_stop_does_not_count(self):
        result = observe(TransportGuest(stop_reply=bytes([248])))
        self.assertEqual(result["status"], "Blocked")
        self.assertEqual(result["trace"][3]["host_to_rhythm"], ["0ffc0000"])
        self.assertEqual(result["trace"][3]["rhythm_to_host"], ["0ff80000"])

    def test_guest_stop_can_arrive_in_final_drain(self):
        self.assertEqual(observe(TransportGuest(drain=bytes([252])))["status"], "Passed")
        self.assertEqual(observe(TransportGuest(bytes([252]), bytes([250])))["status"], "Blocked")

    def test_guest_start_can_arrive_during_first_clock(self):
        result = observe(TransportGuest(start_reply=b"", clock_reply=bytes([250]), stop_reply=bytes([252])))
        self.assertEqual(result["transport_before_stop"], [250])
        self.assertEqual(result["status"], "Passed")

    def test_already_stopped_guest_does_not_confirm_a_second_stop(self):
        result = observe(TransportGuest(clock_reply=bytes([252]), stop_reply=bytes([252])))
        self.assertEqual(result["transport_before_stop"], [250, 252])
        self.assertEqual(result["status"], "Blocked")
