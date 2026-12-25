"""The hub rack (engines and patches on Tracks 2-8) saves with the project's parts file."""
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chain import Chain, build_serve_host
from hub_walkthrough import CARD
from rhythm_card import project, wav
from rhythm_project_format import pattern_offset
from test_hub_parts_format_compat import part_file
from test_hub_resample_sequence import many_notes_file

RACK = 88          # 8 entries of 11 bytes (firmware/hub-parts-file.h)
ENTRY = 11


class HubRackSave(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.host = build_serve_host(cls.folder.name, hub=True)

    def chain(self, samples=None):
        c = Chain(self.host, {}, card=CARD, hub=True)
        self.addCleanup(c.close)
        c.card.accept_writes = True
        c.card.samples.update(samples or {})
        c.pump(1500)
        c.to_bridge("rhythm", [0xcf, 5])
        c.pump(100)
        return c

    @staticmethod
    def pick(c, number, steps):
        """Sample, then a number 3-8 tapped: Choose engine steps from WTS; SEL picks."""
        c.rhythm_tap(8)
        c.rhythm_tap(number - 1)
        c.fm1_turn("SELECT", steps)
        c.pump(100)
        c.fm1_tap("SEL")
        c.pump(300)

    def rack(self, c):
        return [c.fm1_value(f"hub_rack_{i}") for i in range(RACK)]

    @staticmethod
    def pack_files(pack):
        # Existing format fixtures: distinct part records and patches, a WAV of
        # silence only, and identical reserved names/slots in both packs.
        source = part_file(2, 1) if pack == 7 else many_notes_file()
        n = struct.unpack_from("<I", source, 40)[0]
        body = bytearray(source[44:44+n])
        if body[5] & 8:
            rack = bytearray(body[-RACK:]); del body[-RACK:]
        else:
            rack = bytearray(RACK)
        body[5] |= 8 | 32
        rack[ENTRY:ENTRY+4] = bytes([2, 32, 1, 70])
        rack[2*ENTRY] = 3  # Track 3 Resample
        rack[3*ENTRY:3*ENTRY+5] = bytes([6, 1, 40 if pack == 7 else 91, 0, 48])
        take = wav([0] * (480 if pack == 7 else 960), 48000)
        refs = bytes([4]) + len(take).to_bytes(3, "little") + struct.pack("<I", zlib.crc32(take)) + bytes(40)
        body += rack + refs
        wave = source[8:40] + struct.pack("<I", len(body)) + body + bytes(len(body)&1) + source[44+n+(n&1):]
        return {2: ("02_CB Parts 06-0001.wav", b"RIFF" + struct.pack("<I", len(wave)) + wave),
                3: ("03_CB Take 01.wav", take)}

    def select_pack(self, c, pack, files, observe=True):
        c.rhythm.pack = c.card.pack = pack
        c.card.projects = {5: ("Same title", project("Same title", [0]*8))}
        c.card.samples = dict(files)
        if observe:
            reply, = c.rhythm.receive([0xF0, 0, 0x20, 0x29, 1, 0x63, 0x49, 0xF7])
            c._hub_in(reply); c.pump(200)

    @staticmethod
    def focus_resample(c):
        c.rhythm_tap(8); c.rhythm_tap(2); c.pump(4000)

    def test_pack_discovered_during_parts_settings_does_not_open_unknown_project(self):
        c = self.chain()
        self.select_pack(c, 7, self.pack_files(7))
        # A's slot notice is still current while the hardware is switched to B.
        # Discover the pack change when the pending recall queries settings.
        c._hub_in([0xcf, 5]); c.pump(100)
        self.select_pack(c, 8, self.pack_files(8), observe=False)
        start = len(c.hub_log)
        self.focus_resample(c)
        self.assertEqual(c.fm1_value("direct_project"), 0)
        opens = [m for _, way, m in c.hub_log[start:] if way == "F->R" and m[:8] == [240,0,32,41,1,99,3,64]]
        self.assertEqual(opens, [], "a changed pack invalidates A before any file session")
        self.assertEqual(c.card.reads, [])
        self.assertEqual(c.card.writes, [])
        # A new applied notice, including the same slot, may now recall B.
        c._hub_in([0xcf, 5]); c.pump(100)
        self.focus_resample(c)
        self.assertIn((5, 8, 2), c.card.reads)
        self.assertIn((5, 8, 3), c.card.reads)
        self.assertEqual(c.fm1_value("hub_part_notes"), 8)

    def test_same_title_and_slot_recall_exact_pack_parts_and_take(self):
        c = self.chain()
        for pack in (7, 8, 7):
            with self.subTest(pack=pack):
                self.select_pack(c, pack, self.pack_files(pack))
                start = len(c.card.reads)
                c._hub_in([0xcf, 5]); c.pump(100)
                self.focus_resample(c)
                self.assertEqual(c.card.reads[start:], [(5, pack, 2), (5, pack, 3)])
                self.assertEqual(c.fm1_value("track_kind3"), 3)
                self.assertEqual(c.fm1_value("track_kind4"), 6)
                self.assertEqual(c.fm1_value("hub_rack_35"), 40 if pack == 7 else 91)
                self.assertEqual(c.fm1_value("hub_part_notes"), 2 if pack == 7 else 8)
                self.assertEqual(c.fm1_value("take_frames"), 221 if pack == 7 else 441)
                self.assertEqual(c.fm1_value("take_pcm_hash"), 0)
                self.assertEqual(c.fm1_value("take_playing"), 0)
                self.assertEqual(c.card.writes, [])
        # A new link still needs an applied notice. Then recall A from its own bytes.
        c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail"))); c.pump(150)
        c.fm1_cmd("usbh plug Circuit_Rhythm", lambda t: t.startswith(("ok", "fail"))); c.pump(400)
        self.assertEqual(c.fm1_value("direct_project"), 0)
        start = len(c.card.reads)
        c._hub_in([0xcf, 5]); c.pump(100)
        self.focus_resample(c)
        self.assertEqual(c.card.reads[start:], [(5, 7, 2), (5, 7, 3)])
        self.assertEqual(c.fm1_value("hub_part_notes"), 2)
        self.assertEqual(c.fm1_value("take_frames"), 221)
        self.assertEqual(c.card.writes, [])

    def test_offline_save_as_reopens_both_exact_projects(self):
        self.offline_save_as_recall(False)

    def test_whole_pack_save_as_preserves_unrelated_song_recall(self):
        self.offline_save_as_recall(True)

    def offline_save_as_recall(self, whole_pack):
        root=Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as folder:
            local=Path(folder);pack=local/"copied";out=local/"duplicate"
            (pack/"Sessions").mkdir(parents=True);(pack/"PCM").mkdir()
            native=bytearray(project("Same title",[3]+[0]*7))
            native[8:12]=(1).to_bytes(4,"little")  # v1 synthetic fixture, not a physical SAVE
            (pack/"Sessions"/"05_Same title.ncs").write_bytes(native)
            files=self.pack_files(7)
            files[0]=("00_Drum.wav",wav([0]*480,48000))
            if whole_pack:
                # A third unrelated song with a different saved rack, notes
                # and take; its files must survive in their original slots.
                third=bytearray(native);third[16:26]=b"Third song"
                (pack/"Sessions"/"11_Third song.ncs").write_bytes(third)
                third_files=self.pack_files(8)
                third_parts=bytearray(third_files[2][1])
                third_parts[44+struct.unpack_from("<I",third_parts,40)[0]-48]=21
                files[19]=("19_CB Parts 12-0001.wav",bytes(third_parts))
                files[20]=("20_CB Take 03.wav",third_files[3][1])
                (pack/"GridFx").mkdir()
                (pack/"GridFx"/"00_GRIDFX.ncg").write_bytes(bytes([13])*112)
            for name,body in files.values():(pack/"PCM"/name).write_bytes(body)
            expected=local/"expected.json";proposal=local/"proposal.json"
            proposal.write_text(json.dumps({"songId":"22222222-2222-4222-8222-222222222222",
                                            "name":"Duplicate","projectSlot":9}))
            make_manifest="""
import {draftCopiedSong} from './tools/song_snapshot.mjs';
import {encodeSongManifest} from './web/song-publication.js';
import {writeFileSync} from 'node:fs';
const [pack,path]=process.argv.slice(1);
const identity={songId:'11111111-1111-4111-8111-111111111111',revision:1,name:'Same title',
  binding:{libraryId:'fixture',packId:'fixture-pack',packSlot:6,projectSlot:6}};
const {manifest}=await draftCopiedSong(identity,pack);
for(const feature of Object.values(manifest.features))if(feature.state==='unsupported')feature.state='absent';
manifest.features.engineAssignments.state='present';
writeFileSync(path,encodeSongManifest(manifest));
"""
            subprocess.run(["node","--input-type=module","-e",make_manifest,str(pack),str(expected)],
                           cwd=root,check=True,capture_output=True)
            command="duplicate-pack-copy" if whole_pack else "duplicate-copy"
            result=subprocess.run(["node",str(root/"tools/song_snapshot.mjs"),command,str(pack),
                                   str(expected),str(proposal),str(out)],cwd=root,check=True,capture_output=True)
            report=json.loads(result.stdout)
            self.assertEqual(report["state"],command+"-verified")
            self.assertEqual(report["stage"],"unpublished")
            copied=report["candidate"]
            parts=next(f["locator"]["slot"] for f in copied["files"] if f["kind"]=="cbpt")
            take=next(f["locator"]["slot"] for f in copied["files"] if f["kind"]=="take")
            self.assertNotEqual(parts,2);self.assertNotEqual(take,3)
            # Boot from the actual new folder, not constructed destination
            # fixtures. The shipped module reports applied project parity.
            c=Chain(self.host,{},pack=7,hub=True,hub_project=False)
            self.addCleanup(c.close)
            c.card.projects={int(p.name.split("_",1)[0]):(p.stem.split("_",1)[1],p.read_bytes())
                             for p in (out/"Sessions").glob("*.ncs")}
            c.card.samples={int(p.name.split("_",1)[0]):(p.name,p.read_bytes()) for p in (out/"PCM").glob("*.wav")}
            c.pump(1500)
            self.assertEqual(c.fm1_value("direct_project"),0)
            sequence=[(5,2,3,40,2,221),(8,parts,take,40,2,221)]
            if whole_pack:
                sequence.append((11,19,20,91,8,441))
                self.assertEqual((out/"GridFx"/"00_GRIDFX.ncg").read_bytes(),bytes([13])*112)
                self.assertEqual((out/"Sessions"/"11_Third song.ncs").read_bytes(),third)
            sequence.append((5,2,3,40,2,221))
            for slot,archive,audio,depth,notes,frames in sequence:
                before=len(c.card.reads)
                c.rhythm.apply_project(slot);c.pump(1200)
                self.assertEqual(c.fm1_value("direct_project"),slot+1)
                self.focus_resample(c)
                self.assertEqual(c.card.reads[before:],[(5,7,archive),(5,7,audio)])
                self.assertEqual(c.fm1_value("hub_rack_35"),depth)
                self.assertEqual(c.fm1_value("hub_part_notes"),notes)
                self.assertEqual(c.fm1_value("take_frames"),frames)
                self.assertEqual(c.fm1_value("take_playing"),0)
            # A change to the copy's independent take never damages A's
            # stored bytes or recall, and B refuses its stale reference.
            name,data=c.card.samples[take];altered=bytearray(data);altered[44]^=1
            c.card.samples[take]=(name,bytes(altered))
            c.rhythm.apply_project(8);c.pump(1200);self.focus_resample(c)
            self.assertEqual(c.fm1_value("take_frames"),0)
            c.rhythm.apply_project(5);c.pump(1200);self.focus_resample(c)
            self.assertEqual(c.fm1_value("take_frames"),221)
            self.assertEqual(c.card.samples[3],files[3])
            self.assertFalse(c.card.writes)
            self.assertEqual((pack/"Sessions"/"05_Same title.ncs").read_bytes(),native)

    def test_recovered_previous_revision_reopens_old_and_current_song(self):
        root=Path(__file__).resolve().parents[2]
        with tempfile.TemporaryDirectory() as folder:
            local=Path(folder);pack=local/"copied";out=local/"recovery";snapshot=local/"retained"
            (pack/"Sessions").mkdir(parents=True);(pack/"PCM").mkdir()
            native=bytearray(project("Same title",[3]+[0]*7))
            native[8:12]=(1).to_bytes(4,"little")
            native_path=pack/"Sessions"/"05_Same title.ncs"
            native_path.write_bytes(native)
            old_files=self.pack_files(7)
            old_files[0]=("00_Drum.wav",wav([0]*480,48000))
            for name,body in old_files.values():(pack/"PCM"/name).write_bytes(body)
            expected=local/"old.json";current=local/"current.json";proposal=local/"proposal.json"
            proposal.write_text(json.dumps({"songId":"22222222-2222-4222-8222-222222222222",
                                            "name":"Previous","projectSlot":9}))
            make_manifest="""
import {draftCopiedSong} from './tools/song_snapshot.mjs';
import {encodeSongManifest} from './web/song-publication.js';
import {writeFileSync} from 'node:fs';
const [pack,path,revision]=process.argv.slice(1);
const identity={songId:'11111111-1111-4111-8111-111111111111',revision:Number(revision),name:'Same title',
  binding:{libraryId:'fixture',packId:'fixture-pack',packSlot:6,projectSlot:6}};
const {manifest}=await draftCopiedSong(identity,pack);
for(const feature of Object.values(manifest.features))if(feature.state==='unsupported')feature.state='absent';
manifest.features.engineAssignments.state='present';
writeFileSync(path,encodeSongManifest(manifest));
"""
            def cli(*args):
                return subprocess.run(["node",str(root/"tools/song_snapshot.mjs"),*map(str,args)],
                                      cwd=root,check=True,capture_output=True)
            subprocess.run(["node","--input-type=module","-e",make_manifest,str(pack),str(expected),"1"],
                           cwd=root,check=True,capture_output=True)
            cli("retain-copy",pack,expected,snapshot)
            current_files=self.pack_files(8)
            current_files[0]=("00_Drum.wav",wav([1]*480,48000))
            for name,body in current_files.values():(pack/"PCM"/name).write_bytes(body)
            changed=bytearray(native);changed[20]^=1;native_path.write_bytes(changed)
            subprocess.run(["node","--input-type=module","-e",make_manifest,str(pack),str(current),"2"],
                           cwd=root,check=True,capture_output=True)
            report=json.loads(cli("recover-previous-copy",pack,current,expected,snapshot,proposal,out).stdout)
            self.assertEqual(report["state"],"previous-version-copy-verified")
            old=report["candidate"]
            parts=next(f["locator"]["slot"] for f in old["files"] if f["kind"]=="cbpt")
            take=next(f["locator"]["slot"] for f in old["files"] if f["kind"]=="take")
            sample=next(f["locator"]["slot"] for f in old["files"] if f["kind"]=="sample")
            self.assertNotEqual(sample,0)
            c=Chain(self.host,{},pack=7,hub=True,hub_project=False)
            self.addCleanup(c.close)
            c.card.projects={int(p.name.split("_",1)[0]):(p.stem.split("_",1)[1],p.read_bytes())
                             for p in (out/"Sessions").glob("*.ncs")}
            c.card.samples={int(p.name.split("_",1)[0]):(p.name,p.read_bytes()) for p in (out/"PCM").glob("*.wav")}
            self.assertEqual(c.card.samples[sample][1],old_files[0][1])
            self.assertEqual(c.card.samples[0],current_files[0])
            c.pump(1500)
            for slot,archive,audio,depth,notes,frames in ((5,2,3,91,8,441),(8,parts,take,40,2,221),(5,2,3,91,8,441)):
                before=len(c.card.reads)
                c.rhythm.apply_project(slot);c.pump(1200)
                self.assertEqual(c.fm1_value("direct_project"),slot+1)
                self.focus_resample(c)
                self.assertEqual(c.card.reads[before:],[(5,7,archive),(5,7,audio)])
                self.assertEqual(c.fm1_value("hub_rack_35"),depth)
                self.assertEqual(c.fm1_value("hub_part_notes"),notes)
                self.assertEqual(c.fm1_value("take_frames"),frames)
                self.assertEqual(c.fm1_value("take_playing"),0)
            self.assertFalse(c.card.writes)
            self.assertEqual(native_path.read_bytes(),changed)
            self.assertEqual((pack/"PCM"/"03_CB Take 01.wav").read_bytes(),current_files[3][1])
            cli("verify",expected,snapshot)

    def test_cold_pack_recall_uses_real_grid_applied_beacon(self):
        c = Chain(self.host, {}, pack=8, card=CARD, hub=True, hub_project=False)
        self.addCleanup(c.close)
        self.select_pack(c, 8, self.pack_files(8), observe=False)
        c.pump(1500)
        self.assertEqual(c.fm1_value("direct_project"), 0)
        c.rhythm.apply_project(5); c.pump(1200)
        self.assertIn([0xaf, 67, 5|64], [m for _, way, m in c.hub_log if way == "R->F"])
        self.assertEqual(c.fm1_value("direct_project"), 6)
        self.focus_resample(c)
        self.assertEqual(c.card.reads, [(5, 8, 2), (5, 8, 3)])
        self.assertEqual(c.fm1_value("hub_rack_35"), 91)
        self.assertEqual(c.fm1_value("hub_part_notes"), 8)
        self.assertEqual(c.fm1_value("take_frames"), 441)
        self.assertEqual(c.fm1_value("take_playing"), 0)
        self.assertEqual(c.card.writes, [])

    def test_cold_recall_prefers_newer_listed_parts_including_generation_wrap(self):
        # The old file itself remains byte-valid. Merely verifying that file
        # against an older song manifest would not prove what cold recall plays.
        for old_generation, new_generation in ((1, 2), (9999, 1)):
            with self.subTest(old=old_generation, new=new_generation):
                c = Chain(self.host, {}, pack=7, card=CARD, hub=True, hub_project=False)
                self.addCleanup(c.close)
                files = self.pack_files(7)
                old = bytearray(files[2][1])
                struct.pack_into("<H", old, 50, old_generation)
                newer = bytearray(self.pack_files(8)[2][1])
                struct.pack_into("<H", newer, 50, new_generation)
                # Give the newer Parts its own independent take slot.
                body_len = struct.unpack_from("<I", newer, 40)[0]
                newer[44 + body_len - 48] = 6
                files[2] = (f"02_CB Parts 06-{old_generation:04}.wav", bytes(old))
                files[4] = (f"04_CB Parts 06-{new_generation:04}.wav", bytes(newer))
                files[5] = ("05_CB Take 02.wav", self.pack_files(8)[3][1])
                self.select_pack(c, 7, files, observe=False)
                c.pump(1500)
                c.rhythm.apply_project(5)
                c.pump(1200)
                self.focus_resample(c)
                self.assertEqual(c.card.reads, [(5, 7, 4), (5, 7, 5)])
                self.assertEqual(c.fm1_value("hub_rack_35"), 91)
                self.assertEqual(c.fm1_value("hub_part_notes"), 8)
                self.assertEqual(c.fm1_value("take_frames"), 441)
                self.assertEqual(c.card.samples[2][1], old)
                self.assertEqual(c.card.writes, [])

    def test_missing_or_corrupt_parts_and_changed_take_do_not_inherit_other_pack(self):
        for damage in ("missing", "corrupt", "take_changed"):
            with self.subTest(damage=damage):
                c = self.chain()
                self.select_pack(c, 7, self.pack_files(7))
                c._hub_in([0xcf, 5]); c.pump(100); self.focus_resample(c)
                self.assertEqual(c.fm1_value("hub_part_notes"), 2)
                self.assertGreater(c.fm1_value("take_frames"), 0)
                files = self.pack_files(8)
                if damage == "missing": del files[2]
                if damage == "corrupt": files[2] = files[2][0], b"invalid"
                if damage == "take_changed": files[3] = files[3][0], self.pack_files(7)[3][1]
                self.select_pack(c, 8, files)
                c._hub_in([0xcf, 5]); c.pump(100); self.focus_resample(c)
                self.assertEqual(c.fm1_value("take_frames"), 0)
                self.assertEqual(c.fm1_value("hub_part_notes"), 8 if damage == "take_changed" else 0)
                self.assertEqual(c.fm1_value("track_kind4"), 6 if damage == "take_changed" else 0)
                self.assertEqual(c.card.writes, [])

    def test_rack_comes_back_with_the_project(self):
        c = self.chain()
        self.pick(c, 3, 2)                       # Track 3: Bass
        self.assertEqual(c.fm1_value("track_kind3"), 4)
        before = self.rack(c)
        c.fm1_turn("K1", 9)                      # a Bass edit
        c.pump(200)
        self.pick(c, 4, 4)                       # Track 4: FM
        self.assertEqual(c.fm1_value("track_kind4"), 6)
        c.fm1_turn("K1", 3)                      # an FM edit
        c.pump(200)
        saved = self.rack(c)
        self.assertEqual(saved[2 * ENTRY], 4)
        self.assertEqual(saved[3 * ENTRY], 6)
        self.assertEqual(saved[ENTRY], 2, "Track 2 plays WTS")
        self.assertNotEqual(saved[2 * ENTRY:3 * ENTRY], before[2 * ENTRY:3 * ENTRY], "the Bass edit is in the rack")
        self.assertNotEqual(saved[3 * ENTRY + 1:3 * ENTRY + 5], [1, 64, 0, 48], "the FM edit is in the rack")
        c.fm1_tap("SAVE")
        c.pump(3000)
        self.assertEqual(c.card.written, [(2, "02_CB Parts 06-0001.wav", True)])

        again = self.chain(c.card.samples)
        self.assertEqual(again.fm1_value("track_kind3"), 0, "nothing loads before a slot is in front")
        again.rhythm_tap(8)
        again.rhythm_tap(2)                      # Track 3 in front: the parts file loads
        again.pump(3000)
        self.assertIn((5, 7, 2), again.card.reads)
        self.assertEqual(again.fm1_value("track_kind3"), 4)
        self.assertEqual(again.fm1_value("track_kind4"), 6)
        self.assertEqual(self.rack(again), saved)

    def test_new_parts_archive_preserves_missing_native_base_and_flip(self):
        c = self.chain()
        self.pick(c, 4, 4); c.pump(1500)
        c.fm1_turn("K1", 7); c.pump(100)
        expected = self.rack(c)
        neighbor = bytearray(project("Neighbor", [2]+[0]*7))
        cell = pattern_offset(7, 7)+31*8
        neighbor[cell+2] = 1
        neighbor[cell+5] = 3
        c.card.projects[63] = ("Neighbor", bytes(neighbor))
        before = dict(c.card.samples)
        c.rhythm_tap(25); c.pump(7000)
        self.assertEqual(c.card.written, [(4, "04_CB Parts 06-0001.wav", True)])
        self.assertEqual({k:c.card.samples[k] for k in before}, before)
        self.assertEqual(c.card.projects[63][1], bytes(neighbor))
        self.assertIn((3, 7, 63), c.card.reads)
        self.assertFalse(c.card.session)
        again = self.chain(c.card.samples)
        again.rhythm_tap(8); again.rhythm_tap(3); again.pump(4000)
        self.assertEqual(self.rack(again), expected)

    def test_new_parts_allocation_refuses_unverified_pack(self):
        for fault in ("version", "unknown-base", "unknown-flip", "missing", "crc", "directory", "pcm-directory", "full", "clock", "pack", "same-slot"):
            with self.subTest(fault=fault):
                c = self.chain()
                self.pick(c, 4, 4); c.pump(1000)
                c.fm1_turn("K1", 7); c.pump(100)
                expected = self.rack(c)
                neighbor = bytearray(project("Neighbor", [128 if fault=="unknown-base" else 2]+[0]*7))
                cell = pattern_offset(7, 7)+31*8
                neighbor[cell+2] = 1
                neighbor[cell+5] = 128 if fault=="unknown-flip" else 3
                if fault=="version": neighbor[8]=2
                c.card.projects[63] = ("Neighbor", bytes(neighbor))
                if fault=="missing":
                    file = c.card.file
                    c.card.file = lambda kind,pack,slot,file=file: None if (kind,pack,slot)==(3,7,63) else file(kind,pack,slot)
                if fault=="crc": c.card.bad_crc.add((3,7,63))
                if fault=="full":
                    for slot in range(4,128):
                        c.card.samples[slot] = (f"{slot:03}_Occupied.wav", b"retain")
                before = dict(c.card.samples)
                answer = c.card.answer
                lists, pcm_lists, held, applied = [], [], [], []
                pages = c.fm1_value("track_pages_used")
                def intercept(msg, c=c, fault=fault, answer=answer, lists=lists, pcm_lists=pcm_lists,
                              held=held, applied=applied, neighbor=neighbor):
                    if msg == [240,0,32,41,1,99,3,11,3,7,2,247]:
                        lists.append(True)
                        if fault=="directory" and len(lists)==2:
                            c.card.projects[63] = ("Renamed", bytes(neighbor))
                    replies = answer(msg)
                    if msg == [240,0,32,41,1,99,3,11,5,7,2,247]:
                        pcm_lists.append(True)
                        if fault=="pcm-directory" and len(pcm_lists)==2:
                            rows=[row for row in replies if row[7]==12]
                            assert len(rows)==2
                            return [replies[0], rows[0], rows[0]]
                    if msg[:8]==[240,0,32,41,1,99,3,1] and msg[16:20]==[3,7,63,2]:
                        if fault=="clock":
                            held.extend(replies or [])
                            return [[0xfa],[0xfc]]
                        if fault=="pack": c.rhythm.pack=12
                        if fault=="same-slot":
                            applied.append(True)
                            return [*(replies or []), [0xcf,5]]
                    return replies
                c.card.answer = intercept
                c.rhythm_tap(25); c.pump(8000)
                if held:
                    for reply in held: c._hub_in(reply)
                    c.pump(500)
                self.assertEqual(c.card.writes, [], fault)
                self.assertEqual(c.card.samples, before)
                self.assertFalse(c.card.session)
                if fault not in ("pack", "same-slot"):
                    self.assertEqual(self.rack(c), expected)
                    self.assertEqual(c.fm1_value("track_pages_used"), pages, fault)
                if fault=="same-slot": self.assertTrue(applied)
                self.assertLess(c.fm1_value("hub_part_file"),4)
                c.close()

    def test_second_parts_archive_uses_fresh_pcm_occupancy(self):
        c=self.chain()
        self.pick(c,4,4);c.pump(1000)
        c.fm1_tap("SAVE");c.pump(7000)
        self.assertEqual(c.card.written, [(2,"02_CB Parts 06-0001.wav",True)])
        earlier=c.card.samples[2]
        neighbor=bytearray(project("Neighbor",[3]+[0]*7))
        cell=pattern_offset(7,7)+31*8
        neighbor[cell+2]=1;neighbor[cell+5]=4
        c.card.projects[63]=("Neighbor",bytes(neighbor))
        c.fm1_turn("K1",9);c.pump(100)
        answer=c.card.answer;lists=[]
        def occupy(msg):
            if msg == [240,0,32,41,1,99,3,11,5,7,2,247]:
                lists.append(True)
                if len(lists)==2:c.card.samples[5]=("05_User.wav",wav([123,456],48000))
            return answer(msg)
        c.card.answer=occupy
        c.fm1_tap("SAVE");c.pump(8000)
        self.assertEqual(len(lists),3,c.hub_log_text(30))  # allocation + fresh occupancy + readback
        self.assertEqual(c.card.written[-1],(6,"06_CB Parts 06-0002.wav",True),c.hub_log_text(30))
        self.assertEqual(c.card.samples[2],earlier)
        self.assertEqual(c.card.samples[5][0],"05_User.wav")
        self.assertFalse(c.card.session)

    def test_rhythm_save_button_persists_rack_and_cold_recalls(self):
        c = self.chain()
        self.pick(c, 4, 4)
        c.pump(1500)
        c.fm1_turn("K1", 7); c.pump(100)
        expected = self.rack(c)
        self.assertEqual(expected[3*ENTRY], 6)
        c.rhythm_tap(9); c.pump(250)
        c.rhythm_pad(24); c.pump(60); c.rhythm_pad(24, 0); c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_notes"), 1)
        self.assertEqual(c.card.writes, [])
        start = len(c.hub_log)
        c.rhythm_tap(25); c.pump(4000)  # actual shipped module Save / exit
        self.assertEqual([m for _, way, m in c.hub_log[start:]
                          if way == "R->F" and m == [0xaf, 75, 1]], [[0xaf, 75, 1]])
        self.assertFalse(c.rhythm.running)
        self.assertEqual(c.card.written, [(2, "02_CB Parts 06-0001.wav", True)])
        again = self.chain(c.card.samples)
        again.rhythm_tap(8); again.rhythm_tap(3); again.pump(4000)
        self.assertEqual(self.rack(again), expected)
        again.rhythm_tap(9); again.pump(250)
        self.assertEqual(again.fm1_value("hub_part_notes"), 1)
        self.assertEqual(again.card.writes, [])

    def test_rhythm_projects_exit_is_not_a_save(self):
        c = self.chain()
        self.pick(c, 4, 4); c.pump(1500)
        start = len(c.hub_log)
        c.rhythm_tap(26); c.pump(4000)  # Projects returns to native panel
        self.assertFalse(c.rhythm.running)
        self.assertNotIn([0xaf, 75, 1], [m for _, way, m in c.hub_log[start:] if way == "R->F"])
        self.assertEqual(c.card.writes, [])

    def test_rhythm_save_works_with_another_fm1_view_and_duplicate_inflight(self):
        c = self.chain()
        self.pick(c, 4, 4); c.pump(1500)
        c.fm1_turn("K1", 8); c.pump(100)
        expected = self.rack(c)
        c.fm1_tap("EDIT"); c.pump(1800)
        self.assertEqual(c.fm1_value("cb_page"), 2)
        answer = c.card.answer
        held = []

        def delay_directory(msg):
            replies = answer(msg)
            if msg[7:9] == [0x0b, 5] and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay_directory
        c.rhythm_tap(25); c.pump(400)
        self.assertTrue(held, c.hub_log_text())
        c._hub_in([0xaf, 75, 1]); c.pump(100)
        c.card.answer = answer
        for reply in held:
            c._hub_in(reply)
        c.pump(4000)
        self.assertEqual(c.card.written, [(2, "02_CB Parts 06-0001.wav", True)])
        again = self.chain(c.card.samples)
        again.rhythm_tap(8); again.rhythm_tap(3); again.pump(4000)
        self.assertEqual(self.rack(again), expected)

    def test_rhythm_save_during_running_or_unknown_clock_refuses_without_replay(self):
        for evidence in ([0xfa], [0xf8]):
            with self.subTest(evidence=evidence):
                c = self.chain()
                self.pick(c, 4, 4); c.pump(1500)
                c._hub_in(evidence); c.pump(100)
                c.rhythm_tap(25); c.pump(1000)
                self.assertFalse(c.rhythm.running)
                self.assertEqual(c.card.writes, [])
                c._hub_in([0xfc]); c.pump(3000)
                self.assertEqual(c.card.writes, [], "Stop must not replay a refused Save")

    def test_rhythm_save_during_queued_project_or_unresolved_recall_refuses(self):
        for resolve in (False, True):
            with self.subTest(queued=resolve):
                c = self.chain()
                self.pick(c, 4, 4); c.pump(1500)
                if resolve:
                    c._hub_in([0xcf, 70]); c.pump(100)
                else:
                    # A newly applied project has not yet recalled its rack.
                    c._hub_in([0xcf, 6])
                c.rhythm_tap(25); c.pump(2000)
                self.assertEqual(c.card.writes, [])
                c._hub_in([0xcf, 6]); c.pump(3000)
                self.assertEqual(c.card.writes, [])

    def test_rhythm_save_after_project_change_during_listing_does_not_target_b(self):
        c = self.chain()
        self.pick(c, 4, 4); c.pump(1500)
        answer = c.card.answer
        held = []

        def delay_directory(msg):
            replies = answer(msg)
            if msg[7:9] == [0x0b, 5] and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay_directory
        c.rhythm_tap(25); c.pump(400)
        self.assertTrue(held, c.hub_log_text())
        c._hub_in([0xcf, 6]); c.pump(100)
        c.card.answer = answer
        for reply in held:
            c._hub_in(reply)
        c.pump(4000)
        self.assertEqual(c.card.writes, [])

    def test_rhythm_save_refuses_during_assigned_resample_capture(self):
        c = self.chain()
        self.pick(c, 3, 1); c.pump(1500)  # assigned Resample
        self.assertEqual(c.fm1_value("track_kind3"), 3)
        c.fm1_tap("ENV"); c.pump(70)
        c.fm1_key(0, 96); c.pump(150)
        c.rhythm_tap(25); c.pump(600)
        self.assertEqual(c.card.writes, [])
        c.fm1_key(0, 0); c.fm1_tap("ENV"); c.pump(3000)
        self.assertGreater(c.fm1_value("take_frames"), 100)
        self.assertEqual(c.card.writes, [], "finishing capture cannot replay refused SAVE")

    def test_parts_save_captures_rack_at_request_not_later_edit(self):
        c = self.chain()
        self.pick(c, 4, 4); c.pump(1500)
        c.fm1_turn("K1", 2); c.pump(100)
        expected = self.rack(c)
        pages = c.fm1_value("track_pages_used")
        answer = c.card.answer
        held = []

        def delay_directory(msg):
            replies = answer(msg)
            if msg[7:9] == [0x0b, 5] and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay_directory
        c.fm1_tap("SAVE"); c.pump(400)
        self.assertTrue(held, c.hub_log_text())
        self.assertEqual(c.fm1_value("track_pages_used"), pages+2)
        c.fm1_turn("K1", 4); c.pump(100)
        edited = self.rack(c)
        self.assertNotEqual(edited, expected, "the live patch is still editable")
        c.card.answer = answer
        for reply in held:
            c._hub_in(reply)
        c.pump(4000)
        self.assertEqual(len(c.card.written), 1)
        slot, _, verified = c.card.written[0]
        self.assertTrue(verified)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        data = c.card.samples[slot][1]
        size = struct.unpack_from("<I", data, 40)[0]
        self.assertEqual(list(data[44+size-RACK:44+size]), expected)
        self.assertEqual(self.rack(c), edited, "SAVE must not undo the later live edit")
        again = self.chain(c.card.samples)
        again.rhythm_tap(8); again.rhythm_tap(3); again.pump(4000)
        self.assertEqual(self.rack(again), expected)

    def test_parts_save_snapshot_survives_backup_verification_and_fallback(self):
        c = self.chain()
        self.pick(c, 4, 4); c.pump(1500)
        for turn in (2, 3):
            c.fm1_turn("K1", turn); c.pump(100)
            c.fm1_tap("SAVE"); c.pump(4000)
        self.assertEqual(len(c.card.written), 2)
        older = c.card.samples[2]
        c.card.bad_crc.add((5, 7, 3))
        c.fm1_turn("K1", 4); c.pump(100)
        expected = self.rack(c)
        pages = c.fm1_value("track_pages_used")
        answer = c.card.answer
        held = []

        def delay_verify(msg):
            replies = answer(msg)
            if len(msg) >= 20 and msg[7] == 1 and msg[19] == 2 and not held:
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay_verify
        c.rhythm_tap(25); c.pump(900)
        self.assertTrue(held, c.hub_log_text())
        self.assertEqual(c.fm1_value("track_pages_used"), pages+2)
        c.fm1_turn("K1", 4); c.pump(100)
        edited = self.rack(c)
        self.assertNotEqual(edited, expected)
        c.card.answer = answer
        for reply in held:
            c._hub_in(reply)
        c.pump(5000)
        self.assertEqual(c.card.written[-1], (3, "03_CB Parts 06-0003.wav", True))
        self.assertEqual(c.card.samples[2], older)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)
        data = c.card.samples[3][1]
        size = struct.unpack_from("<I", data, 40)[0]
        self.assertEqual(list(data[44+size-RACK:44+size]), expected)
        self.assertEqual(self.rack(c), edited)
        c.card.bad_crc.add((5, 7, 2))
        writes = len(c.card.writes)
        c.fm1_tap("SAVE"); c.pump(4000)
        self.assertEqual(len(c.card.writes), writes)
        self.assertEqual(c.fm1_value("track_pages_used"), pages)

    def test_parts_save_snapshot_survives_partial_stream_and_releases_on_timeout(self):
        for timeout in (False, True):
            with self.subTest(timeout=timeout):
                c = self.chain()
                self.pick(c, 4, 4); c.pump(1500)
                expected = self.rack(c)
                pages = c.fm1_value("track_pages_used")
                answer = c.card.answer
                stalled = []

                def stall_header(msg, c=c, answer=answer, stalled=stalled):
                    replies = answer(msg)
                    if not stalled and len(msg)>=20 and msg[7]==1 and msg[19]==1:
                        stalled.append(True)
                        c.fm1_cmd("usbh room 24", lambda t: t.startswith(("ok", "fail")))
                    return replies

                c.card.answer = stall_header
                c.fm1_tap("SAVE")
                for _ in range(120):
                    c.pump(50)
                    if stalled and c._hub_sysex: break
                self.assertTrue(stalled)
                self.assertTrue(c._hub_sysex, "a partial write packet is outstanding")
                self.assertEqual(c.fm1_value("track_pages_used"), pages+2)
                c.fm1_turn("K1", 5); c.fm1_turn("K2", 7); c.pump(100)
                edited = self.rack(c)
                self.assertNotEqual(edited, expected)
                if timeout:
                    c.pump(4500)
                    self.assertEqual(c.fm1_value("direct_job"), 0)
                    self.assertEqual(c.fm1_value("track_pages_used"), pages)
                    self.assertEqual(c.card.written, [])
                    c._hub_sysex = []
                c.fm1_cmd("usbh room -1", lambda t: t.startswith(("ok", "fail")))
                c.pump(3500)
                if timeout:
                    self.assertEqual(c.card.written, [])
                    c.fm1_tap("SAVE"); c.pump(7000)
                    expected = edited
                self.assertEqual(len(c.card.written), 1)
                slot, _, verified = c.card.written[0]
                self.assertTrue(verified)
                data = c.card.samples[slot][1]
                size=struct.unpack_from("<I", data, 40)[0]
                self.assertEqual(list(data[44+size-RACK:44+size]), expected)
                self.assertEqual(c.fm1_value("track_pages_used"), pages)

    def test_parts_save_snapshot_released_when_save_refused_or_unplugged(self):
        for unplug in (False, True):
            with self.subTest(unplug=unplug):
                c = self.chain()
                self.pick(c, 4, 4); c.pump(1500)
                pages = c.fm1_value("track_pages_used")
                answer = c.card.answer
                held = []

                def delay_directory(msg, answer=answer, held=held):
                    replies = answer(msg)
                    if msg[7:9] == [0x0b, 5] and not held:
                        held.extend(replies)
                        return []
                    return replies

                c.card.answer = delay_directory
                c.fm1_tap("SAVE"); c.pump(400)
                self.assertTrue(held)
                self.assertEqual(c.fm1_value("track_pages_used"), pages+2)
                if unplug:
                    c.fm1_cmd("usbh unplug", lambda t: t.startswith(("ok", "fail")))
                    c.pump(300)
                else:
                    c._hub_in([0xfa]); c.pump(100)
                    c._hub_in([0xfc]); c.pump(300)
                self.assertEqual(c.fm1_value("track_pages_used"), pages)
                self.assertEqual(c.card.writes, [])

    def test_parts_save_refuses_armed_recording_without_replay(self):
        c = self.chain()
        self.pick(c, 4, 4); c.pump(1500)
        c.fm1_tap("REC"); c.pump(100)
        self.assertEqual(c.fm1_value("hub_part_rec"), 1)
        c.fm1_tap("SAVE"); c.pump(1200)
        self.assertEqual(c.card.writes, [])
        c.fm1_tap("REC"); c.pump(2000)
        self.assertEqual(c.card.writes, [])

    def test_loaded_rack_replaces_engines_picked_before_it(self):
        c = self.chain()
        self.pick(c, 5, 3)                       # Track 5: Chord
        c.fm1_tap("SAVE")
        c.pump(3000)
        self.assertEqual(c.card.written, [(2, "02_CB Parts 06-0001.wav", True)],
                         "an explicit SAVE just after the load quiet window must not be lost")
        again = self.chain(c.card.samples)
        self.pick(again, 6, 5)                   # Track 6: Organ, before the file loads
        again.pump(3000)
        self.assertEqual(again.fm1_value("track_kind5"), 5)
        self.assertEqual(again.fm1_value("track_kind6"), 0, "the project's rack has no Track 6")
        self.assertEqual(again.card.writes, [])

    def queue_save_in_reply_drain(self):
        c = self.chain()
        held = []
        answer = c.card.answer

        def delay_directory(msg):
            replies = answer(msg)
            if (msg[7:9] == [0x0b, 5] and c.fm1_value("hub_parts_listing")
                    and not held):
                # Hold just the real parts-DIR replies until the player has
                # picked the engine. Deliver them to enter the quiet window
                # at a known frame, rather than rely on UI or transport timing.
                held.extend(replies)
                return []
            return replies

        c.card.answer = delay_directory
        self.pick(c, 5, 3)
        self.assertTrue(held, "the actual parts lookup was intercepted")
        self.assertEqual(c.fm1_value("track_kind5"), 5)
        c.card.answer = answer
        for reply in held:
            c.to_bridge("rhythm", reply)
        c.pump(10)
        c.fm1_buttons("SAVE")
        c.pump(10)
        self.assertEqual(c.fm1_value("hub_save_waiting"), 1, "the SAVE waits in the reply-drain window")
        return c

    def test_save_during_reply_drain_then_project_change_never_targets_b(self):
        c = self.queue_save_in_reply_drain()
        c.to_bridge("rhythm", [0xcf, 6])
        c.fm1_buttons()
        c.pump(3000)
        self.assertEqual(c.card.writes, [], "queued A SAVE must not resume in B")

    def test_save_during_reply_drain_then_navigation_finishes_a(self):
        c = self.queue_save_in_reply_drain()
        c.fm1_buttons()
        c.rhythm_tap(8)
        c.rhythm_tap(3)
        c.pump(4000)
        self.assertEqual(c.card.written, [(2, "02_CB Parts 06-0001.wav", True)])


if __name__ == "__main__":
    unittest.main()
