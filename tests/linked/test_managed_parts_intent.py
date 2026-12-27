"""#1231: interrupted first managed SAVE before its Knobs marker exists."""
import shutil
import subprocess
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import test_buddy_play_knob_hub as knobs
import test_managed_auto_recall as auto
import test_song_native_save_handshake_hub as native_save
from chain import Chain, build_serve_host
from hub_walkthrough import BP_CARD
from rhythm_card import project
from test_hub_song_open import text_hash


def replace_file(folder, name, old, new):
    path = folder / name
    source = path.read_text()
    assert source.count(old) == 1, old
    path.write_text(source.replace(old, new))


def mark_writer(folder):
    # Current CBP1 v1/v2 encodings remain untouched in ordinary builds.
    replace_file(folder, "app.c", '#include "direct-rhythm.h"',
                 'struct hpf_state;\nstatic void ns_intent_begin(const struct hpf_state *);\n'
                 'static unsigned ns_intent_version=2;\n#include "direct-rhythm.h"')
    replace_file(folder, "hub-parts-file.h", "if(q==4)return 2;",
                 "if(q==4)return ns_intent_version;")
    replace_file(folder, "hub-parts-file.h",
                 "static void hpf_start_write(struct hpf_state *f,unsigned target){",
                 "static void hpf_start_write(struct hpf_state *f,unsigned target){\n    ns_intent_begin(f);")
    header = Path(native_save.__file__).with_name("native_save_handshake_hub.h").read_text()
    replace_file(folder, "app.c", header, header + """
static void ns_intent_begin(const struct hpf_state *f){
    /* Freeze the marker at actual write preparation; never choose a
       different header byte midway through streaming on a context edge. */
    ns_intent_version=(ns_name.length && ns_test_gate.phase==SNS_VERIFIED &&
        bs_join_state==BS_PARTS && f->pack==ns_test_gate.target.pack &&
        f->project==ns_test_gate.target.slot)?3:2;
}
""")


def mark_reader(folder):
    replace_file(folder, "app.c", '#include "direct-rhythm.h"',
                 'struct hpf_state;\nstatic int ns_intent_parts(struct hpf_state *);\n'
                 '#include "direct-rhythm.h"')
    replace_file(folder, "app.c", '#include "managed_auto_recall.h"',
                 '#define NS_TEST_PARTS_INTENT 1\n#include "managed_auto_recall.h"\n'
                 'static int ns_intent_parts(struct hpf_state *f){'
                 'return (f==&ns_o_parts && ns_o.state==NSO_PARTS) || ns_o_part_target(f);}')
    replace_file(folder, "hub-parts-file.h", "if(b!=1 && b!=2)f->rd_bad=1;",
                 "if(b!=1 && b!=2 && (b!=3 || !ns_intent_parts(f)))f->rd_bad=1;")
    # In this successor gate the candidate Parts marker must be present.
    # v2 is still the normal legacy format, not a marked managed revision.
    replace_file(folder, "managed_song_cold_open.h",
                 'if(!ns_o_wave("cbpt",ns_o_parts.rd_size) ||',
                 'if(ns_o.raw[48]!=3 || !ns_o_wave("cbpt",ns_o_parts.rd_size) ||')


class ManagedPartsIntent(auto.ManagedAutoRecall):
    @classmethod
    def setUpClass(cls):
        base_writer = native_save.instrument
        base_auto = auto.instrument_auto

        def writer(folder, preflight=False, managed=False):
            base_writer(folder, preflight, managed)
            if managed:
                mark_writer(folder)

        def reader(folder):
            base_auto(folder)
            mark_reader(folder)

        with (patch.object(native_save, "instrument", side_effect=writer),
              patch.object(auto, "instrument_auto", side_effect=reader)):
            super().setUpClass()

    def joined_rig(self, *args, **kwargs):
        c = super().joined_rig(*args, **kwargs)
        answer = c.card.answer
        self.cut_files = None
        self.before_parts_files = None

        def capture(msg):
            if (msg[:8] == knobs.FILES + [1] and len(msg[8:-1]) >= 20
                    and msg[16:20] == [5, 7, 2, 1]
                    and self.before_parts_files is None):
                self.assertFalse(c.card.written)
                self.before_parts_files = dict(c.card.samples)
                self.before_parts_projects = dict(c.card.projects)
                self.assertNotIn(2, self.before_parts_files)
                self.assertNotIn(3, self.before_parts_files)
                self.assertNotIn(4, self.before_parts_files)

            # The actual first Knobs upload request, after the real Parts
            # write, naming, complete readback and settings verification.
            if (msg[:8] == knobs.FILES + [1] and len(msg[8:-1]) >= 20
                    and msg[16:20] == [5, 7, 3, 1]
                    and self.cut_files is None):
                self.assertEqual(len(c.card.written), 1)
                self.assertIn("CB Parts 06-0001.wav", c.card.written[0][1])
                self.assertIn((5, 7, 2), c.card.reads)
                self.cut_files = dict(c.card.samples)
                self.cut_projects = dict(c.card.projects)
                self.assertNotIn(3, self.cut_files)
                self.assertNotIn(4, self.cut_files)
            return answer(msg)

        c.card.answer = capture
        return c

    def test_cut_after_native_before_parts_has_no_new_buddy_data(self):
        self.assertIsNotNone(self.before_parts_files)
        self.assertEqual(self.before_parts_projects, self.cut_projects)
        # No historical archives existed in this first-revision experiment.
        # The native commit is not rolled back or reported as a whole song.
        c = self.direct_rig(self.before_parts_files)
        self.select_target(c)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertFalse(c.fm1_value("ns_parts_applied"))
        self.assertNotIn((5, 7, 2), c.card.reads)
        self.assertNotIn((5, 7, 3), c.card.reads)
        self.assertFalse(c.card.writes)

    def test_actual_cut_before_knobs_must_not_recall_managed_parts(self):
        self.assertIsNotNone(self.cut_files)
        self.assertEqual(self.cut_projects, self.projects)
        self.assertEqual(self.cut_files[2][1][48], 3)
        c = self.direct_rig(self.cut_files)
        self.select_target(c)
        self.assertEqual(c.fm1_value("ns_notes"), 0,
                         "Parts-only managed interruption was mistaken for legacy")
        self.assertFalse(c.fm1_value("ns_parts_applied"))
        self.assertEqual(c.fm1_value("ns_auto"), 4)
        self.assertEqual(c.fm1_value("songs_open_status"), text_hash("Managed song - Open in Songs"))
        self.assertFalse(c.card.writes)

    def test_complete_marked_parts_reopens_actual_saved_notes_and_knobs(self):
        parts = self.saved[2][1]
        knob = self.saved[3][1]
        self.assertEqual(parts[48], 3)
        self.assertEqual(knob[48], 4)
        self.assertEqual(int.from_bytes(knob[56:60], "little"), len(parts))
        self.assertEqual(int.from_bytes(knob[60:64], "little"), zlib.crc32(parts))
        self.assertEqual(self.cut_files[2], self.saved[2])
        auto.ManagedAutoRecall.test_complete_managed_parks_then_verified_open_works(self)

    def test_explicit_open_refuses_actual_parts_only_cut(self):
        self.refuse(self.cut_files)

    def test_truncated_parts_header_is_not_positive_legacy_evidence(self):
        files = dict(self.cut_files)
        name, data = files[2]
        files[2] = name, data[:49]
        c = self.direct_rig(files)
        self.select_target(c)
        self.assertEqual(c.fm1_value("ns_auto"), 4)
        self.assertEqual(c.fm1_value("ns_notes"), 0)
        self.assertFalse(c.fm1_value("ns_parts_applied"))
        self.assertFalse(c.card.writes)

    def test_old_compiled_reader_refuses_marked_parts_and_bridge_decoder(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        host = build_serve_host(folder.name, hub=True)
        c = Chain(host, {}, card=BP_CARD, hub=True)
        self.addCleanup(c.close)
        c.card.samples = dict(self.cut_files)
        c.card.projects = {**self.cut_projects, 0: ("Control", project("Control", [0] * 8))}
        c.pump(1800)
        c._hub_in([0xFC]); c.pump(100)
        c._hub_in([0xCF, 0]); c.pump(100)
        c.rhythm_tap(8); c.rhythm_tap(2); c.pump(1500)
        c._hub_in([0xCF, 5]); c.pump(100)
        c.rhythm_tap(8); c.rhythm_tap(2); c.pump(6000)
        self.assertEqual(c.fm1_value("direct_project"), 6)
        self.assertEqual(c.fm1_value("hub_part_notes"), 0)
        self.assertIn((5, 7, 2), c.card.reads)
        self.assertFalse(c.card.writes)
        # Check the real old browser-side parser if Node is installed. Its
        # file decoder must refuse the candidate too, not silently downgrade.
        node = shutil.which("node")
        if node:
            wav = Path(folder.name) / "marked-parts.wav"
            wav.write_bytes(self.cut_files[2][1])
            root = Path(__file__).resolve().parents[2]
            script = """
import {readFileSync} from 'node:fs';
import {decodeStandaloneParts} from './web/standalone-parts.js';
try { decodeStandaloneParts(new Uint8Array(readFileSync(process.argv[1]))); }
catch(e) { if (String(e).includes('unsupported parts version')) process.exit(0); throw e; }
process.exit(1);
"""
            subprocess.run([node, "--input-type=module", "-e", script, str(wav)],
                           check=True, cwd=root)

    def test_actual_legacy_parts_only_cut_is_not_marked_and_recalls(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        copytree = shutil.copytree

        def old_writer(src, dst, *args, **kwargs):
            result = copytree(src, dst, *args, **kwargs)
            if Path(src).resolve() == native_save.FIRMWARE:
                native_save.instrument(Path(dst), preflight=True)
            return result

        with patch("shutil.copytree", side_effect=old_writer):
            host = build_serve_host(folder.name, hub=True)
        previous = self.host
        try:
            self.host = host
            self.managed = False
            writer, dispatch, _ = native_save.PreflightNativeSaveHub.attempt(self, {2, 3, 4})
            self.assertEqual(len(dispatch), 1)
            self.assertEqual(writer.card.samples[2][1][48], 2)
            # The cut has actual ordinary v2 bytes, with no Knobs or title.
            self.projects = dict(self.cut_projects)
            writer.close()
        finally:
            self.host = previous
            self.managed = True
        c = self.direct_rig(self.cut_files)
        self.select_target(c)
        self.assertEqual(c.fm1_value("ns_auto"), 3)
        self.assertEqual(c.fm1_value("ns_notes"), 2)
        self.assertTrue(c.fm1_value("ns_parts_applied"))
        self.assertFalse(c.card.writes)


for _name in dir(auto.ManagedAutoRecall):
    if _name.startswith("test_") and _name not in ManagedPartsIntent.__dict__:
        setattr(ManagedPartsIntent, _name, None)


if __name__ == "__main__":
    unittest.main()
