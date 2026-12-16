"""Synthetic fixtures for the validator. Passing these is not a firmware boot result."""
import unittest

from version_proof import check_capture


class VersionProof(unittest.TestCase):
    query = "f00020290070f7"
    reply = "f00020290070 01 02 00 00 01 01 02 00 3a 32 40 02 f7"

    def pair(self, reply=None):
        return [[">", 0, self.query], ["<", 5, self.reply if reply is None else reply]]

    def test_repeated_exchanges(self):
        frames = self.pair() + [[">", 123, self.query], ["<", 123.5, self.reply]]
        self.assertEqual(check_capture({"frames": frames}), 2)

    def test_direction_and_order(self):
        for rows in ([], self.pair()[:1], self.pair()[1:], self.pair()[::-1],
                     [[">", 0, self.query], [">", 1, self.reply]],
                     [[">", 0, self.query], [">", 1, self.query], ["<", 2, self.reply]],
                     self.pair() + [["<", 6, self.reply]], self.pair() + [[">", 6, self.query]],
                     [["?", 0, self.query]], [[">", 1, self.query], ["<", 0, self.reply]]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                check_capture({"frames": rows})

    def test_rejects_echo_other_build_identity_and_corrupt_frames(self):
        for reply in (self.query, "f07e7f0602f7", self.reply[:-2],
                      self.reply.replace("00 3a 32", "00 2c 4a"),
                      self.reply.replace("20","21"), self.reply.replace("40 02","00 02"),
                      self.reply.replace("01","81",1), self.reply.replace("3a","ba")):
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                check_capture({"frames": self.pair(reply)})

    def test_rejects_malformed_transcripts(self):
        for data in ({}, {"frames": None}, {"frames": [["<"]]},
                     {"frames": [[">", float("nan"), self.query]]},
                     {"frames": [[">", 0, "not hex"]]}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                check_capture(data)


if __name__ == "__main__":
    unittest.main()
