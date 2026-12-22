"""ARP from the Rhythm through the whole route (#586, contract rows BDY-01 and
BDY-02). With Track 3 Bass focused in the shipped Buddy Grid module, holding
Mixer and tapping Note sends one ARP request for that slot (AF 5C). The real
bridge asks the compiled FM-1 to open ARP on that lane (SysEx 109) exactly once.
Opening neither changes the lane's mode, opens the FM-1 mixer, restarts nor
writes the Rhythm, and FM-1 SELECT then changes only that lane's mode. Track 2
WTS opens its own live ARP the same way (SysEx 109 with its engine kind).

Resample has no ARP, so the chord on it opens nothing, and neither does a stale
request for Track 3 once the focus has moved to the drum kit."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host, lane_storage, node_ok, hub_covered  # noqa: E402

try:
    import unicorn  # noqa: F401
except ImportError:
    unicorn = None

CB = [0xF0, 0x7D, 0x43, 0x42]
SAMPLE, NOTE, MIXER = 8, 9, 14            # Rhythm buttons
ARP_OPEN = 109                            # bridge → FM-1: open ARP on a slot
BASS, WTS, RESAMPLE = 3, 2, 4             # Buddy track numbers in the stored project
SLOTS = "CircuitBuddy.Slots.7.5"


@unittest.skipIf(unicorn is None, "unicorn is not installed")
@unittest.skipUnless(node_ok(), "Node 26 or later is not installed")
class BassArpChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name)

    def setUp(self):
        storage = lane_storage()                      # Track 2 WTS, Track 3 Bass
        slots = json.loads(storage[SLOTS])
        slots.append({"type": 3, "phrase": slots[2]["phrase"]})   # Track 4 Resample
        storage[SLOTS] = json.dumps(slots)
        self.c = Chain(self.host, storage)
        self.addCleanup(self.c.close)
        self.c.pump(1500)

    def focus(self, number):
        """Sample + a number: focus that Buddy track."""
        c = self.c
        c.rhythm_press(SAMPLE)
        c.pump(30)
        c.rhythm_tap(number - 1)
        c.rhythm_press(SAMPLE, False)
        c.pump(300)

    def mixer_note(self):
        """Hold Mixer, tap Note, release Mixer. Returns the module's CR words to
        the bridge (AF xx yy, as lists) and the ARP-open SysEx sent to the FM-1."""
        c, sent = self.c, []
        since = len(c.to_fm1)

        def send(msgs):
            for msg in msgs:
                sent.append(list(msg))
                c.to_bridge("rhythm", msg)
            c.pump(30)

        send(c.rhythm.button(MIXER, True))
        send(c.rhythm.button(NOTE, True))
        send(c.rhythm.button(NOTE, False))
        send(c.rhythm.button(MIXER, False))
        c.pump(300)
        arp = [m for m in c.to_fm1[since:] if m[:5] == CB + [ARP_OPEN]]
        return [m for m in sent if m[:1] == [0xAF]], arp

    def arp(self):
        return self.c.fm1_value("cb_arp_open"), self.c.fm1_value("cb_arp_mode")

    @hub_covered('test_hub_controls_chain.HubArpChain')
    def test_mixer_note_opens_arp_on_the_focused_bass_lane_once(self):
        c = self.c
        self.focus(BASS)
        self.assertEqual(c.reports[-1], "Track 3 · Bass")
        page = c.fm1_value("cb_page")
        self.assertEqual(self.arp(), (0, 0))
        words, arp = self.mixer_note()
        self.assertEqual(words, [[0xAF, 0x5C, 2]], "one ARP request for slot 2")
        self.assertEqual(arp, [CB + [ARP_OPEN, 2, 0xF7]], "the bridge opens Bass ARP once")
        self.assertEqual(self.arp(), (1, 0), "open, mode unchanged")
        self.assertEqual(c.fm1_value("mixer_open"), 0, "the chord is not a plain Mixer tap")

        # Again: still open, mode still Off.
        self.mixer_note()
        self.assertEqual(self.arp(), (1, 0))
        c.fm1_turn("SELECT", 1)
        c.pump(100)
        self.assertEqual(self.arp(), (1, 1), "SELECT sets Up on the Bass lane")
        c.fm1_tap("HOME")
        c.pump(100)
        self.assertEqual(self.arp()[0], 0)
        self.assertEqual(c.fm1_value("cb_page"), page)

        # Track 2 WTS keeps its own mode.
        self.focus(WTS)
        words, arp = self.mixer_note()
        self.assertEqual(words, [[0xAF, 0x5C, 1]])
        self.assertEqual(arp, [CB + [ARP_OPEN, 1, 2, 0xF7]], "WTS opens its live ARP (kind 2)")
        self.assertEqual(self.arp(), (1, 0), "WTS is still Off")
        self.assertEqual(c.rhythm.restarts, 0)
        self.assertEqual(c.rhythm.pattern_writes, [])

    @hub_covered('test_hub_controls_chain.HubArpChain')
    def test_resample_and_a_stale_request_open_nothing(self):
        c = self.c
        self.focus(RESAMPLE)
        self.assertEqual(c.reports[-1], "Track 4 · Resample")
        words, arp = self.mixer_note()
        self.assertEqual(words, [[0xAF, 0x5C, 3]], "the module still asks")
        self.assertEqual(arp, [], "Resample has no ARP")
        self.assertEqual(self.arp()[0], 0)

        # Focus Bass, then the drum kit; a late Track 3 request is refused.
        self.focus(BASS)
        self.focus(1)
        since = len(c.to_fm1)
        c.to_bridge("rhythm", [0xAF, 0x5C, 2])
        c.pump(200)
        self.assertEqual([m for m in c.to_fm1[since:] if m[:5] == CB + [ARP_OPEN]], [])
        self.assertEqual(self.arp()[0], 0)
        self.assertEqual(c.rhythm.restarts, 0)


if __name__ == "__main__":
    unittest.main()
