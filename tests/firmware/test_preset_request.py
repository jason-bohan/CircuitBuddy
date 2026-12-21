# SPDX-License-Identifier: MPL-2.0
"""What the FM-1 asks the Rhythm for when PRESETS turns on the Buddy Play page.

The other Buddy Play tests play back a directory reply whatever was asked, so they passed while
the FM-1 was asking for a sample's data. This checks the request itself."""
import unittest

import test_direct_rhythm as direct
from test_direct_rhythm import PREFIX, frame, listing
from test_native_blunt import open_blunt


class PresetRequest(unittest.TestCase):
    def test_presets_ask_for_the_sample_directory_not_sample_data(self):
        reply = listing(5, 80, "80_Blunt.wav")
        script = open_blunt("usbh pkt 0aab7e56", "80_Blunt.wav")
        self.assertEqual(script[-len(reply):], reply)
        # Accept the file session, then stop before any listing: only the FM-1's requests are left.
        sent = direct.DirectRhythm.replay(self, script[:-len(reply)] + frame(PREFIX + [4]))
        requests = [msg[len(PREFIX):-1] for msg in sent if msg[:len(PREFIX)] == PREFIX]
        self.assertEqual(requests, [[64], [11, 5, 1, 2]])   # open a session; list samples (5) of pack 1


if __name__ == "__main__":
    unittest.main()
