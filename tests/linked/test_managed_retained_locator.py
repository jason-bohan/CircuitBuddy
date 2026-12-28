"""#1231: durable retained-native locator bound to the real prior A."""
import base64
import os
import shutil
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import test_managed_retained_post_result as post


def name(pack, source, gen, target, native_crc, title_crc):
    context = ((pack << 13) | (source << 7) | gen).to_bytes(3, "big")
    raw = context + native_crc.to_bytes(4, "big") + title_crc.to_bytes(4, "big")
    return f"{target:02}_R1{base64.b32encode(raw).decode().rstrip('=')}.ncs"


def instrument_locator(folder):
    """Change only the isolated successor's retained filename encoder."""
    shutil.copy2(Path(__file__).with_name("retained_native_locator.h"), folder)
    path = folder / "app.c"
    text = path.read_text()
    before = text.index("    ns_b.name[0]=(char)('0'+target/10);")
    end = text.index("    ns_r.active=ns_r.native_read=0;", before)
    post.retention.intent.replace_file(folder, "app.c", text[before:end], """
    ns_b.name_len=rnl_name(ns_b.name,ns_pf_target.pack,ns_pf_target.slot,
                         ns_r.old_title.body[4],target,ns_r.native,st_crc(&ns_r.old_title));
    if(!ns_b.name_len){ns_b_fail("Native retention locator unverified");return 1;}
""")
    post.retention.intent.replace_file(folder, "app.c", "static int ns_b_start(void){",
                                      '#include "retained_native_locator.h"\nstatic int ns_b_start(void){')


class ManagedRetainedLocator(post.ManagedRetainedPostResult):
    @classmethod
    def setUpClass(cls):
        instrument = post.instrument_post_result

        def writer(folder):
            instrument(folder)
            instrument_locator(folder)

        with patch.object(post, "instrument_post_result", side_effect=writer):
            super().setUpClass()
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.locator_peer = Path(directory.name) / "retained-native-locator-peer"
        root = Path(__file__).resolve().parents[2]
        subprocess.run([os.environ.get("CC", "cc"), "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-Wno-unused-function", "-I", str(root / "firmware"), "-I", str(root / "tests/linked"),
                        str(root / "tests/linked/retained_native_locator_peer.c"), "-o", str(cls.locator_peer)],
                       check=True)

    def cold_locator(self, projects, samples, pack=7, source=5, gen=1, parts_slot=2):
        """Fresh independent process; no writes to the simulated card."""
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            args = [str(self.locator_peer), str(pack), str(source), str(gen), str(parts_slot)]
            for slot in (2, 3, 4):
                p = folder / f"archive{slot}"
                if slot in samples:
                    p.write_bytes(samples[slot][1])
                args.append(str(p))
            for slot, (caption, raw) in sorted(projects.items()):
                p = folder / f"native{slot}"
                p.write_bytes(raw)
                args.extend((str(slot), caption, str(p)))
            return subprocess.check_output(args, text=True).strip()

    def test_retained_locator_bound_before_native_dispatch(self):
        c = self.prepare_b(rename=False)
        prior = self.projects[5][1]
        title = self.saved[4][1]
        expected = name(7, 5, 1, 1, zlib.crc32(prior), zlib.crc32(title[44:120]))
        self.assertEqual(len(expected), 27)

        def check_before_result(guest):
            self.assertEqual(guest.card.projects[1][0], expected)
            self.assertEqual(guest.card.projects[1][1], prior)
            self.assertEqual(self.cold_locator(guest.card.projects, guest.card.samples), "VERIFIED 1")
            self.change_native(guest)

        self.assertEqual(len(self.execute_b(c, post_change=check_before_result, probe=False,
                                            allow_retention=True)), 1)
        self.assertEqual(c.fm1_value("ns_managed"), 2)
        self.assertEqual(c.card.projects[1], (expected, prior))
        # All receipts use actual writer bytes, including the real upload cut points.
        projects, complete = dict(c.card.projects), dict(c.card.samples)
        for files in (complete, self.cut_b_parts, self.cut_b_knobs):
            self.assertEqual(self.cold_locator(projects, files), "VERIFIED 1")
        self.assertEqual(c.card.native_writes, [1])
        self.assertEqual([w[0] for w in c.card.written], [5, 6, 7])
        self.assertEqual(c.fm1_value("ns_retained_post"), 1)

        # A valid-looking name by itself, wrong content, missing archival data,
        # duplicate candidates, or wrong pack/source/generation is not a binding.
        invalid = dict(projects)
        del invalid[1]
        self.assertEqual(self.cold_locator(invalid, complete), "REFUSED")
        invalid[1] = (expected, projects[5][1])
        self.assertEqual(self.cold_locator(invalid, complete), "REFUSED")
        invalid[1] = (expected[:-5] + "Z.ncs", prior)
        self.assertEqual(self.cold_locator(invalid, complete), "REFUSED")
        invalid[1] = (expected, prior)
        other = next(i for i in range(64) if i not in invalid)
        invalid[other] = (name(7, 5, 1, other, zlib.crc32(prior), zlib.crc32(title[44:120])), prior)
        self.assertEqual(self.cold_locator(invalid, complete), "REFUSED")
        for fields in ({"pack": 6}, {"source": 4}, {"gen": 2}, {"parts_slot": 3}):
            with self.subTest(fields=fields):
                self.assertEqual(self.cold_locator(projects, complete, **fields), "REFUSED")
        for slot in (2, 3, 4):
            incomplete = {i: f for i, f in complete.items() if i != slot}
            self.assertEqual(self.cold_locator(projects, incomplete), "REFUSED")
        wrong = dict(complete)
        replaced = bytearray(title)
        replaced[56] = ord("Z")
        replaced[120:124] = zlib.crc32(replaced[44:120]).to_bytes(4, "little")
        self.assertEqual(zlib.crc32(replaced), zlib.crc32(title))
        wrong[4] = (complete[4][0], bytes(replaced))
        self.assertEqual(self.cold_locator(projects, wrong), "REFUSED")
        self.assertEqual(c.card.projects, projects)
        self.assertEqual(c.card.samples, complete)
        # B still opens in the existing cold current reader when the real
        # changed native file and retained locator are present. No owner
        # selection of A is attempted in this binding-only patch.
        second_cutoff = c.join_cutoff
        c.close()
        base_projects = self.projects
        try:
            self.projects = projects
            cold = self.cold(complete, expected_title="AA")
            start = len(cold.hub_log)
            cold.fm1_tap("SEL")
            cold.pump(15000)
            self.assertEqual(cold.fm1_value("ns_open"), 7)
            self.assertEqual(cold.fm1_value("ns_applied_gen"), 2)
            self.assertEqual(self.last_cutoff(start), second_cutoff)
            self.assertEqual(cold.card.projects[1], (expected, prior))
            self.assertEqual(cold.card.samples, complete)
            self.assertFalse(cold.card.writes)
            cold.close()
        finally:
            self.projects = base_projects


for _name in dir(post.ManagedRetainedPostResult):
    if _name.startswith("test_") and _name not in ManagedRetainedLocator.__dict__:
        setattr(ManagedRetainedLocator, _name, None)


if __name__ == "__main__":
    unittest.main()
