"""#542: Go CR against the real Arrhythmia 7474 host in Renode.

Builds a synthetic card with Modules/02cbgrid.mod, opens Buddy Grid with the
picker, starts the transport from the panel, runs the bridge's own Go CR
uploader, and saves what the host did to docs/evidence/go-cr-renode-7474.json
(tools/emulation_dashboard/go_cr_renode.py). It needs the staged 7474 guest
and Renode 1.17.1, so it runs only on the bench PC."""
import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/emulation_dashboard"))


@unittest.skipUnless(os.getenv("CB_LIVE_RHYTHM_PANEL") == "1", "requires the staged Renode 7474 guest")
class GoCrRenode(unittest.TestCase):
    def test_go_cr_on_the_7474_guest(self):
        import time
        from go_cr_renode import build_card, rehearse
        from rhythm_panel_transport import make_guest, press_transport
        out = Path(os.getenv("CB_GO_CR_EVIDENCE", ROOT / "docs/evidence/go-cr-renode-7474.json"))
        with make_guest(sd_image=build_card(), itcm=True) as guest:
            evidence = rehearse(guest, lambda g: press_transport(g, "play"), bad_crc=True,
                                node=os.getenv("CB_NODE", "node"))
        evidence["recorded"] = time.strftime("%Y-%m-%d")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(evidence, indent=2) + "\n")

        # The evidence is the point; these only check that each question got an answer.
        self.assertIsNotNone(evidence["picker"]["pad"], "Buddy Grid opened from the synthetic card")
        self.assertEqual(evidence["result"], "done")
        go = evidence["go_cr"]
        self.assertIn(next(iter(go["outcome"])), ("done", "error"))
        self.assertIn("to_ack", go["out_of_front_ms"])
        self.assertIn("start_resent", go)
        self.assertIn("loader_crc_ok", go)


if __name__ == "__main__":
    unittest.main()
