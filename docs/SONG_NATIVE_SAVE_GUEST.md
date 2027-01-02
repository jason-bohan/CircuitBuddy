# One-gesture SAVE experiment (#1231)

This is a Renode experiment. The stock 5706 application runs with a private
source build of Arrhythmia's `devkit-abi3`. It has neither the release 7474
feature set nor its memory layout. The guest image must stay in Renode.
Nothing here changes the shipped FM-1, Grid, the upstream release or a real
card. See the [unmodified 7474 panel trace](RHYTHM_RENODE.md#observed-native-panel-save-on-7474-1231).

## What the confirmation means

The FM-1 host probes the stopped project before confirmation. One SAVE tap
freezes the Buddy snapshots and sends exactly one in-place request. The
extension runs the stock UI action on Main, checks that the first event
armed SAVE and rechecks the destination before confirming. A pre-armed
panel, Shift, a running transport, another active page or module, non-SD
backing and wrong identity fail admission. There is no Save As request.

An earlier F_CLOSE occurs **before** opening the destination. A subsequent
save can reuse that open file. The guest instead observes the project's
F_WRITE call at 0x0802E036 and the F_SYNC call at 0x0802E0A4. It checks the
live store, exact pack directory and project prefix, offset zero, the full
169092-byte write and a successful sync on the same file. It returns
CRC-32 of the bytes offered to the write. The FM-1 must separately read
the complete file, verify transfer CRC, RUSE, target and the frozen lease,
then compare that CRC before handing off to the Parts and Knobs writers.
An unchanged project can legitimately return the same CRC again.

### Private guest protocol

```text
F0 00 20 29 00 60 13 01 op tx[5] pack slot [status crc[5]] F7
```

The bracketed suffix appears only in a terminal result. Integers use
five 7-bit groups, most significant first. The top group is at most 15.
Pack is the settings protocol ID 1–31, slot is 0–63. Command 13 is
experimental within this local devkit build. It has no upstream assignment.

| op | Direction | Meaning |
| --- | --- | --- |
| 0 | host to guest | Probe a destination with a fresh increasing nonzero ID |
| 1 | guest to host | Ready for one matching confirmation within two seconds |
| 2 | host to guest | Confirm the same ID, pack and slot once |
| 3 | guest to host | Terminal status and CRC, echoing that request |

Status 0 means full write and sync. Errors carry zero CRC. Codes are
1 rejected, 2 Save Lock, 3 busy, 4 canceled,
5 I/O or timeout and 6 identity changed. A timeout after dispatch or
identity change can leave the project changed. Never retry automatically.
While READY is outstanding, Main rechecks admission on each poll. If it
observes a changed project, running transport or busy state, returning to
the old state cannot revive that READY. A matching confirmation before
expiry gets status 4. A change entirely between polls can still escape
detection. Transaction IDs prevent replay within this guest boot only.

The guest checks that the live project buffer stays the same across the
first panel tap. If arming or revalidation fails, the panel may still be
armed. The extension blocks further requests until guest reboot and never
sends a cleanup tap that could commit. It also blocks further requests
after timeout or any post-dispatch error. A second observed write to the
same file before completion invalidates the first CRC. A failed repeat
sync overrides earlier success. These checks cover the instrumented call
sites only. They cannot undo a write or recover an older revision.

## Save Lock on the private 5706 guest

The [Rhythm manual](https://userguides.novationmusic.com/hc/en-gb/articles/25494352755730-Circuit-Rhythm-appendix)
describes holding Shift and Save at power-on to toggle the lock.
`save_lock.py` boots two fresh guests from the same disposable card seed,
releases both switches and probes stopped pack 2, slot 0. It never sends
confirmation. The normal boot should reply READY. The Shift+Save boot
should reply with status 2 and zero CRC.

In the paired trial the stock permission word stayed at `0x0F`. Field 2
of the project observer at `save + 0x18` changed from `0x6281C` to
`0x6281D`. The stock SAVE branch tests that low bit at `0x0804ED98`.
The guest checks permission before the first tap. An invalid observer
(`0xFFFFFFFF`) or missing general permission still returns generic
rejection. This observation is specific to the pinned build and does
not verify persistence across boots on owner hardware.

## Interrupted combined SAVE in the linked host

The test hub handles the USB detach event before the disconnected poll
path stops running. A new connection to the same pack and project cannot
inherit permission from the old link.

| Detach point | What the host knows |
| --- | --- |
| READY, before confirmation | Permission expired. No native SAVE was sent. |
| Confirmation sent, no result | Native outcome unknown. Do not replay SAVE. |
| Success reported, readback footer missing | Native bytes unverified. Do not publish Buddy files. |

`test_native_save_disconnect.py` reconnects the simulated USB host and
delivers stale replies. Check that the frozen name and snapshot pages
are released, no new request goes out and no Buddy file is written.
`test_song_native_save_handshake_hub.py` also injects terminal refusals.
Only an explicit status 2 displays “Rhythm Save Lock”. A refused probe
leaves the draft editable. A refusal after confirmation drops the frozen
copy and a late success cannot start readback.

For cold recovery, `test_protected_previous_pcm_identity.py` supplies
damaged files with valid transport checksums. The presence of Parts,
Knobs and Title directory entries does not establish a complete revision.
Current must refuse incomplete B. Explicit Previous may use verified A
without rewriting B's native project. If A's protected source is damaged,
Previous must refuse too. This models recovered bytes on disposable media.
It does not establish FAT or SD controller behavior during power loss.

## File sessions and live sequence memory

The stock file service borrows the first 153,600 bytes of live project
RAM for its buffers. During a session the sequence fields in that region
are invalid. Judge preservation only after END completes. Never use a
same-slot Program Change to recover the buffer. It discards later edits.

In the pinned guest, BEGIN calls 0x080536D2 with DSP word address E80000,
the live store pointer and length 0x29484. A write watchpoint on step 6
then observed the buffer clear at 0x08022C28. END calls 0x08053690 for
0x25800 bytes. The halfword write at 0x080464D0 restored zeros in the
original model because the stand-in discarded bulk data. Older traces in
this document reflect that limitation.

The stand-in now retains the borrowed prefix in SPI byte order. BEGIN sends
`10 E8 00` and `20 01 00` separately followed by data blocks. END combines
the two words under one select, clocks four dummy bytes, then reads up to
8192 bytes per address. The final transfer at `10 E9 20` reads 6144 bytes.
The model has no project selector, pad or file knowledge.

The empty-session control compares every borrowed byte before BEGIN and
twice after END, toggling step 6 on and then off in separate sessions.
It also compares the native project and sample on the exported card with
the input and reports both disk hashes. No SAVE or reload occurs.
This covers orderly sessions only. Do not assume that interrupted sessions
or concurrent edits are safe. Repeat on hardware with disposable media
before enabling the gesture.

## Interrupted file sessions

The private 5706 guest checks the low byte at `0x20006DE8`. Stock sets
it at `0x0803FE7A` and clears it at `0x0803FE94` after restoring the
borrowed buffer. A queued END or a plausible project header cannot prove
release. An observed open session revokes READY. A new probe while the
session is open returns BUSY. A session observed during the native write,
sync or final poll invalidates completion and blocks retry until guest boot.

The optional `--interrupt` control uses the private guest only. It opens
and closes the file service within one READY window, then checks that
the old confirmation returns canceled. In a second session it delays
END beyond the deadline, probes while busy, sends END explicitly and
requires a fresh READY. Both cycles check the borrowed bytes. This test
keeps USB connected throughout. It cannot prove recovery after unplug,
power loss or a transition entirely between observations.

## Reproduce on a disposable guest

Use the private [Renode stage](RHYTHM_RENODE.md#find-the-guest-switch),
the [pinned Arrhythmia source](https://github.com/llcoolkm/arrhythmia/tree/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30)
and the original unpacked 5706 application. The builder checks input hashes
and runs upstream's source builder on a temporary copy. It produces only a
raw guest image. Use Linux, Renode 1.17.1, dosfstools, mtools, Python,
a C compiler and the linked test dependencies including Unicorn.
Upstream expects clang, llvm-readelf-21 and llvm-objcopy-21. This run used
Clang and LLVM 19.1.7 with local tool-name aliases for those two utilities.

```sh
model=tools/rhythm-renode/native-save
work=$(mktemp -d)
python3 -I "$sdk/tools/syx.py" unpack "$stock_syx" "$work/5706.bin"
python3 "$model/build_guest.py" "$sdk" "$work/5706.bin" "$work/guest.bin"
python3 "$model/preserve.py" "$stage" "$stage/rhythm.bin" "$renode"
python3 "$model/preserve.py" "$stage" "$work/guest.bin" "$renode" --interrupt
python3 "$model/save_lock.py" "$stage" "$work/guest.bin" "$renode"
python3 "$model/exercise.py" "$stage" "$work/guest.bin" "$renode"
python3 "$model/joined_guest.py" "$stage" "$work/guest.bin" "$renode"
python3 -B -m unittest discover -s tests/firmware -p 'test_song_native_save*.py'
python3 -B -m unittest discover -s tests/linked -p test_song_native_save_handshake_hub.py
```

The peer run in pack 2 slot 0 returned CRC `92B17A12` and the project
[hash from the panel run](rhythm-save-7474.json). The fresh process
loaded step 6 on and level 83, then a deliberate unsaved toggle and
same-slot reload restored the step. The current peer checks the live step
after file readback without reloading. The deliberate reload occurs only
in the separate cold-boot control.

A separate fault run changed the guest SD model's response for the directory
CMD24 at byte 0x100E00 after 9000 ms from command complete to command timeout.
The project bytes were intact in the control, but F_SYNC returned 1. The
extension sent status 5 and CRC zero. The compiled peer reported UNKNOWN
without handing off. The sector is specific to the one-project FAT fixture.

## Linked host result

The linked run used the existing Songs detail rig with Grid and Blunt in
the performance stand-in. The temporary host copy loads
`tests/linked/native_save_handshake_hub.h` and the test driver probes
automatically before the simulated button tap. The guest handles the SAVE
transaction and **all file-service messages during the save**. Settings
and performance traffic outside these messages still use the stand-in.
The adapter drives the two clocks separately, so the observed times are
neither dock latency nor production timeout settings.

The fixture starts with an existing project at pack 7 slot 5, a control
at slot 0 and no saved title. The editor enters `AA`. One FM-1 SAVE tap
commits the native project, then the frozen Parts and Knobs, then the
title via the existing guarded writer. The terminal message received was
`f0 00 20 29 00 60 13 01 03 00 00 00 00 01 07 05 00 08 48 4a 47 11 f7`.
After closing the guest, the exported card contained these files.

| File | Bytes | Observed CRC-32 |
| --- | ---: | --- |
| 05_Walk Kit.ncs | 169092 | 8912A391 |
| 02_CB Parts 06-0001.wav | 4998 | D9079526 |
| 03_CB Knobs 06-0001.wav | 4896 | D7E17195 |
| 04_CB Title 06-0001.wav | 4932 | 623DBF06 |

Both Knobs and Title carried native CRC 8912A391. The seed and control
project stayed unchanged. A fresh compiled host found AA at slot 5 from
the extracted files without writing. This is a cold title lookup, separate
from the native cold-boot test. The linked controls also inject a later
knob edit, wrong CRC, failed Knobs readback, project change and late result.

## Release blockers

* The public [source build constraints](ARRHYTHMIA_OWN_BUILD.md) still
  apply. The source extension uses the stock 5706 UI and specific call
  sites. It cannot be applied to a released 7474 image as a module.
* Scope is an isolated, stopped, single-editor first save. There is no
  production handshake, persistent transaction allocator, hardware Save
  Lock proof, Grid-initiated route, title replacement or same-slot rollback.
  A file mismatch after dispatch can already mean a changed native project.
* Before enabling a live gesture, protect the previous revision, preflight
  capacity for all three Buddy files, and verify live sequence restoration
  on hardware after END. Test interruption, reconnect, a second editor and
  the actual USB dock. Leave #1231 open until those cases are addressed.

## Separate compiled-host capacity experiment

`PreflightNativeSaveHub` uses the same temporary-host writer and a deterministic
native peer, not the Renode guest. It enables the experimental first-revision
preflight only in that host. The historical guest route above is intentionally
separate from this capacity test. Its earlier live-store observations
used the original DSP stand-in.

At the explicit name SAVE, the host freezes the Buddy Parts, Knobs and title.
It uses the actual strict PCM directory and complete, sealed saved-project
reference scan to require three empty, unreferenced slots. Prior same-project
Parts, Knobs, title or legacy archive-family rows refuse this first-revision
experiment rather than rotate or recover an older revision. Native SAVE is not
issued with fewer than three empty, unreferenced PCM IDs. This counts logical
PCM addresses, not physical FAT clusters or directory allocation space.
The earlier READY only established provisional capability: the read-only scan
closes before a new transaction probes for the two-second READY lease. A stale
READY cannot confirm the new request. After independent native readback, the
host scans the actual saved references and fresh PCM directory again. It also
requires three slots at the existing Parts writer's final allocation, so a
newly occupied or referenced slot cannot consume the title's space before
Parts is written. A failed check after native commit explicitly reports that
native SAVE happened but Buddy preflight refused; it is not a rollback.

```sh
PYTHONPATH=tests:tests/bench:tests/browser:tests/firmware:tests/rhythm:tests/store:tests/linked \
  python3 -m unittest test_song_native_save_handshake_hub.PreflightNativeSaveHub
```

The fail-first fixture had two empty slots: the earlier experiment sent op 2,
changed the synthetic native project, wrote Parts and Knobs, and had no title.
The new route refuses before op 2, while exactly three safe slots allows all
three verified writes and the frozen cutoff (a subsequent edit stays live).
Tests also cover a missing but referenced slot, malformed duplicate PCM rows,
prior or malformed archive rows, transport start during preflight, a new native
reference after SAVE, a late occupied row before Parts allocation, stale
readiness, and silence after dispatch with a late result.

This proves the ordering and capacity guard against synthetic file-service
responses only. It does not reserve physical space against a concurrent editor,
restore previous native bytes, bind a renamed title to the whole revision, or
prove that the additional file sessions preserve live edits in the guest.
Do not enable production routing or treat these results as a hardware pass.


## Separate unchanged-native revision-binding experiment

The first-title route deliberately refuses existing archive history. The next
linked fixture constructs a potential managed interruption with the actual
**legacy** Parts, Knobs and title writers, all on disposable synthetic media.
It is not a reproduction of a failure on the physical dock or a defect in a
legitimate manual save that intentionally keeps its old title. Native pack 7,
slot 5 has identical saved bytes (CRC `E0FC097E`) throughout.

| Media snapshot | Parts / Knobs | Title | Fresh actual Saved Titles + Open |
| --- | --- | --- | --- |
| A, complete | generation 1, cutoff 115 | AA | AA / 115 / Song opened |
| B, captured after Knobs and before intended rename | generation 2, cutoff 103, different Parts CRC | AA | AA / 103 / Song opened |
| B, rename completed | generation 2, cutoff 103 | AAA | AAA / 103 / Song opened |

All three titles and Buddy files came from actual compiled writers. The fresh
readers start on a different control project, locate the title, complete the
manual pack/project guide and invoke SEL Open. They make no writes. The cut B
bytes are also the legitimate deliberate keep-AA outcome of the manual route;
a title bound only to native CRC cannot distinguish those intents. The existing
Previous Versions action can recall the retained A with matching native bytes.

The test-only C peer in `tests/linked/song_revision_binding_peer.c` explores
an **unassigned** candidate v4 Knobs pairing record. It uses the existing v3
pairing bytes (exact Parts size/CRC and native CRC) plus 8 bytes: expected
title WAV size and verified `st_record` core CRC-32 in little-endian order.
**Whole-title-WAV CRC is not valid identity evidence:** the actual AA and AAA
files have identical whole-file CRCs because each embeds its body checksum
and has a fixed suffix. The initial full-file-CRC candidate failed; the
independently recomputed record-core CRC differs and covers generation,
pack, slot, native CRC and title. It validates the
native RUSE and actual title with existing observers; its Parts observation is
limited to real writer-verified fixture bytes, WAV framing and exact hash.
The candidate bytes are constructed from the real v3 fixture in the test,
**not written by the production firmware**. Normal v1–3 manual behavior remains
separate. No extra PCM address for a separate publication record is required
for this candidate, although increasing the file size can consume more space.

With an unchanged native project, verify both independently observed candidate
revisions before deciding: an intended rename whose expected title is missing
or different is incomplete, and the retained complete A can be **offered**, not
automatically opened. The uncut rename and an explicit keep-AA binding can
both be complete. A changed native CRC cannot restore absent historical native
bytes. The peer also rejects a cut after Parts before Knobs, torn Knobs,
corrupt or missing title, corrupted Parts, wrong project identity and an
unverified native binding. It does not offer an unverified previous title. It assumes a separate
validated archive locator/generation order, which still needs live integration.

```sh
PYTHONPATH=tests:tests/bench:tests/browser:tests/firmware:tests/rhythm:tests/store:tests/linked \
  python3 -m unittest test_song_revision_recovery
```

This proves a candidate binding and the reason it is necessary, not the final
managed writer or a production Saved Titles/Open fix. Those readers must
actually inspect the binding, distinguish legacy from managed files, preserve
previous revisions and handle interruption during publication before enabling
managed SAVE. Native state continuity, physical media low-space/short-write
controls and dock acceptance remain open on #1231.

## Managed first-revision writer experiment

The opt-in `ManagedTitleSaveHub` compiles a temporary copy of the actual
Knobs and title writers with the candidate v4 record above. The ordinary
firmware and the preceding native guest and first-title preflight builds
remain on v3. It is still limited to a previously unused archive history
and the deterministic synthetic native peer. At the Knobs write, after
verified native readback and the actual frozen Parts write, the temporary
host constructs the expected generation-1 title from the frozen name,
pack, slot and native CRC using `st_init`. It writes the 24-byte pairing
record as part of the existing Knobs WAV; the usual Knobs writer computes
the file size and transport CRC, writes the archive, and reads it back.
The experimental confirmation requires the parsed version and all 24
pairing bytes to match. Knobs verification does **not** publish the managed
revision. The existing title writer still performs exact-byte readback
and final settings verification; only its successful completion with a
matching record-core CRC and size establishes the managed commit.

In the actual compiled first-revision path the original assertion expected
v4 but found v3. The new tests check actual written Parts size/CRC, native
CRC, independently computed title-core CRC and size, and the frozen knob
row after a later live edit. A substituted valid title with a different
name but the very same full-file CRC is refused by the exact-byte title
reader; a changed Knobs binding refuses before the title write. Neither
negative publishes the managed revision.

This is a writer experiment, not a managed reader or shipped version
assignment. Ordinary v1–3 readers in this isolated host still reject v4
for normal recall; the candidate v4 decoder is used only when verifying
its own write. A production Saved Titles/Open gate, revision history,
native retention, session continuity for the real guest, actual filesystem
capacity, and physical dock testing remain open under #1231.

## Managed first-revision cold Open experiment

`tests/linked/test_managed_song_cold_open.py` uses actual saved media from
the preceding managed writer, then boots a separate FM-1 host on a distinct
control project. No Python serialization of the candidate Knobs is used for
the positive case. The existing host's first cold Open did not restore the
saved Cutoff: the actual writer froze 115, but the normal reader played 127.
Its normal v4 recall was deliberately unsupported.

The opt-in cold reader uses the guide's ordered directory and verified
native project. It permits exactly one generation-1 Parts, Knobs and title
locator. It holds the guide and defers automatic Buddy recall while reading
all three via the existing direct file reader. It verifies the Parts with
the real non-applying `hpf_parse_byte`/archive validation, Knobs framing,
version, row hashes and exact pairing, and the title with `st_finish`.
The candidate record must match independently observed native CRC,
Parts size/CRC and title size/core CRC. It re-reads the native file after
this proof. Neither missing title nor a different title with the same
whole-file CRC is allowed to reach the live parsers.

For a complete cohort the same SEL Open gesture continues down the actual
Open path. The subsequent Parts and Knobs reads are compared byte-for-byte
with the verified preflight copies **before** replay into the original live
parsers. Only matching Parts, v4 Knobs, and a fully verified native/title
cohort produce the successful managed result. Corrupt, missing, ambiguous
or replaced files refuse; this is not an automatic rollback. The legacy
production host is unchanged.

The prototype holds bounded buffers in the **temporary host only** and
refuses prior revision history and assigned takes rather than guessing.
The native sample references are checked by the guide, not certified against
historical sample PCM; no native backup is created. The regular Parts loader
still clears old live pages at read start, so preserving an already-edited
RAM performance through a late I/O failure needs its own design and tests.
Concurrent-editor atomicity, full previous-generation recovery, actual
physical storage capacity, real guest live-store continuity, and the
production Saved Titles/Open experience remain open. Do not flash this
test variant or interpret its synthetic-card results as a physical pass.

The original eight focused compiled cases passed: the positive cold Open restored
both saved notes and Cutoff 115, while the missing-title, same-full-CRC
wrong title, wrong Parts binding and ambiguous generations refused without
applying notes or knobs (including after leaving the refused guide).
A native change at final readback also refused before Buddy application.
Replacing Parts or Knobs between preflight and recall refused the changed
bytes and did not report a completed managed Open. The latter cases do
not establish restoration of all prior RAM contents.

### Late interruption during cold Open

The temporary Current reader re-reads the approved title after native
verification and any PCM receipt scan. It compares the full bytes against
the original copy before releasing the guide. A removed title or a
substituted name with an identical whole-file CRC must leave zero notes
and send no saved Cutoff. If Knobs fail after Parts replay, the reader
discards those newly loaded Parts and clears their identity. It cannot
recover an older in-memory performance that the loader already released.
The checks do not lock the directory against a concurrent writer.

## Managed automatic recall interlock experiment

The explicit cold Open gate alone did not cover direct native Rhythm
Project selection. On a fresh compiled host with actual managed writer
media and missing Title slot 4, selecting pack 7/project 5 from the Rhythm
(Program Change in the stand-in), stopping and focusing the Grid's Track
2 loaded two saved Buddy notes without entering Songs. Expected zero;
the fail-first regression reproduced the alternate route.

The opt-in automatic-recall experiment examines the existing fresh Parts
directory before the normal loader enters the live parser. It probes each
listed Knobs file read-only, validates transport and ordinary v1–3
framing, generation, flags and unique row hashes. It defers the Buddy Play
automatic preset read during this classification, even when Buddy Play is
the first view. An ordinary verified legacy cohort keeps the ordinary
automatic Parts and Knobs recall. A v4 marker **parks** the Buddy recall
even if the title might be intact: recognition of a format is not proof
of a complete managed revision. The player can still select the native
project normally and can explicitly use the preceding verified cold Open.
Unverified, ambiguous or recognisably malformed Knobs locators park rather
than guess at a legacy fallback in this dedicated experiment. A project
notice, interrupted read or transport Start retires the probe; a subsequent
eligible Stop/selection obtains fresh directory evidence.

The tests exercise Grid and Buddy Play entry points, intact/missing/wrong
title (including identical whole-file checksum), a real legacy writer
control, explicit verified Open after parking, the managed refusal of
legacy Open-anyway on a changed native file, damaged/malformed Knobs,
and cancellation during a probe. Disallowing auto recall of candidate
media does not undo the native Project selection. A successfully parked
managed cohort requires the explicit #1241 route, not a guessed Open.

This is still an isolated test host and is **not** a production format
rollout. A cut after Parts but before a v4 Knobs file exists cannot be
identified from legacy-compatible archives alone. The version probe is
not a durable intent record or a concurrency lease; old-reader
compatibility, existing managed revisions/retention, assigned takes,
historical native PCM and native backup, and a non-disturbing real guest
session remain separate prerequisites. More work is needed to avoid
clearing previous edited live Parts after a failed actual recall.

The ten focused automatic-recall cases passed on the compiled stand-in.
The incomplete/complete managed automatic paths both parked, the complete
one subsequently restored its actual two notes and Cutoff via explicit
Open, and the real legacy v3 writer control retained two notes and its
saved Cutoff without using Songs. Start and native project change during
the probe did not apply Parts; both required a fresh classification.
No test wrote media on recall.

## Parts intent marker experiment (before the Knobs write)

The preceding version probe cannot classify an interruption **after Parts
but before Knobs** when the actual Parts WAV is still a legacy v2 file.
The fail-first fixture captures the actual synthetic card at the first
Knobs upload header, after Parts naming, readback and final settings
verification. No Knobs or title file exists at that instant. With the
original candidate writer and the #1242 auto-recall host, normal native
Project selection then applied two Buddy notes: the cut looked like a
legitimate old Parts-only save.

The next opt-in writer emits an **unassigned CBP1 Parts version 3** marker
in that same actual WAV, only for the verified-native managed first
revision. The writer latches the header version at Parts write preparation;
its payload layout stays the same as version 2. The existing
actual Parts writer checks the whole marked file, and the candidate v4
Knobs pairs with its exact size and CRC. No extra PCM address is needed.
The dedicated successor auto-recall host probes all listed Parts versions
before the existing Knobs probes and parks a marked file even when no
Knobs or title exists. An incomplete/unreadable recognition probe cannot
establish ordinary legacy media. An actual v2 Parts-only legacy save can
still recall automatically. This is a conservative full-file probe in
the synthetic host, not a claim about hardware read speed.

The dedicated explicit Open accepts the marked layout only through the
existing non-applying Parts verifier and exact managed v4 pairing/title
gate; only a verified reread is replayed into the real Parts parser.
The old, uninstrumented compiled FM-1 parser and the existing browser
standalone Parts decoder reject the unsupported marker for a single
first-generation file. Their behaviour with an unrelated older fallback
or arbitrary malformed/renamed files is **not** a general compatibility
or migration contract. Neither candidate format is assigned in released
firmware, and old builds must not receive candidate media.

The marker addresses the actual cut at the Parts/Knobs boundary. It is
not a durable record **before** native dispatch and cannot roll back
native bytes already committed. A first revision with no Parts at all
has no new Buddy data to apply; existing revisions need their own retained
native bytes and recovery contract. A corrupted version byte that happens
to describe otherwise valid legacy bytes cannot be distinguished without
a separately trusted intent/identity record. Prior live-RAM preservation,
assigned takes, historical native PCM, concurrent-editor leases, actual
storage capacity, the real guest's live state continuity, and physical
verification remain open.

Seven focused cases passed using the latched writer: actual snapshots
before Parts and immediately before Knobs, valid complete marked save
and cold Open, explicit refusal and truncated Parts header, older
compiled reader/browser decoder rejection, and actual legacy v2
Parts-only automatic recall. The completed marked song restored the
same two notes and frozen Cutoff; all recall paths were read-only.

## Append a second managed revision experiment (unchanged native)

The first-revision route intentionally refused existing archive history.
The fail-first case now uses actual marked managed writer output A (title
AA), plus a distinct live B draft and explicit AAA rename in a separate
temporary host on the **same saved native file**. The first-only probe
returned false rather than save B. This experiment is limited to exactly
one existing complete generation of each archive family; it is not
permission to rotate, overwrite or reclaim a prior copy.

At B confirmation the isolated successor freezes the new performance
and editor name, the previously inspected title record and native CRC.
The existing sealed pack reference scan and strict directory must find
three new safe PCM IDs and exactly the prior Parts, Knobs and title
locators, generation 1. The actual file service independently reads
each old archive before native dispatch: marked Parts with the
non-applying real Parts parser, verified v4 Knobs framing, unique rows and
pairing, and the title with its exact record and embedded/core CRC.
The candidate binding must validate the same native, Parts and title;
the inspected native file is read again before requesting fresh READY.
The verified native completion must have the same CRC as A. If it
changes, native history is not retained by this experiment and the Buddy
writes are refused. The prior three files are reread after completion
and compared byte-for-byte with those earlier observations, and the final
ordinary allocation must still find the exact old locators and three
fresh addresses. Prior bytes are not written or rotated. The actual
generation-2 Parts/Knobs/title writers persist the new performance and
rename. The v4 pairing records the actual new marked Parts and new title
core, and title readback remains its commit point.

The fixture captures the actual media at the B Parts/Knobs and
Knobs/title boundaries. An independent candidate verifier can distinguish
the old complete A, incomplete B and completed new cohort from those
real writer bytes. The old A bytes can still be reopened when its cohort
is isolated. This does **not** implement actual multi-revision Previous
selection on the full pack; that is a separate reader integration step.
A changed saved native file requires retained historical native bytes,
not a guessed rollback. This dedicated experiment deliberately refuses
assigned takes, multiple prior generations, malformed/changed old
cohorts or insufficient fresh space. A real concurrent-editor lease,
physical capacity, prior live-RAM preservation, production format
migration, native guest continuity and dock acceptance remain open.
The temporary host buffers are not a production memory-budget design.

The focused cases passed: the complete B writes only slots 5/6/7
(generation 2, AAA) with different Parts payload and frozen Cutoff;
all A files in slots 2/3/4 remain unchanged. The actual cut snapshots
show the candidate binding rejecting incomplete B and offering the
verified A, while uncut B verifies. The isolated old A cohort still
reopens with its actual notes and Cutoff. Corrupt prior Knobs, a valid
different prior title with the same whole-file CRC, two free slots, and
native change before dispatch refuse without a native request. Native
change or prior archive mutation after dispatch refuse new Buddy writes.
A late third-slot loss at final allocation refuses without rotation.

## Cold Current Open with two managed revisions

The first-only explicit reader refused a complete second revision from
the actual two-generation writer (A AA and B AAA with different notes
and Cutoff). The isolated successor reader admits exactly one locator
for each of generations 1 and 2 in each of the three archive families.
No duplicate generation or aliased slot is accepted. It selects only
the second cohort for Current, checks its actual marked Parts with the
non-applying parser, the Knobs generation and exact pairing, the
verified second title record/core CRC, and the independently reread
native project. The ordinary Open path receives only the selected Parts
and Knobs bytes after exact reread comparison; earlier files are never
applied as a fallback if the selected revision is incomplete or changes.

The fixture uses the actual writer's full pack and both actual cut
snapshots. Current rejects the cut before Knobs, the cut before title,
ambiguous directory entries and a valid-but-wrong title even when its
whole-WAV checksum matches. The completed renamed song is tested through
Songs discovery and the real Open controls; it must restore the second
Parts generation and exact CRC, different performance and frozen
Cutoff, without writes. A late replacement of the selected Knobs file between
preflight and live replay likewise refuses, rather than applies it or
falls back to the previous Cutoff. This is still a test-only successor
with unchanged native bytes; it is not a production reader, a general
migration contract or a proof of Previous. The explicit Previous
selector is deliberately refused by this narrow successor pending its
own verified older-cohort selection. Retained historical native files,
keep-name saves, editor leases, assigned takes, prior live RAM
preservation on a late I/O failure and physical dock acceptance
remain separate.

## Explicit Previous with the actual two-revision pack

The Current-only successor intentionally refused EDIT Previous. The
next opt-in host keeps both ordered directory locators separately:
Current still requires both complete named cohorts; Previous requires
exactly the two Parts generations and unique earlier Knobs and title.
An incomplete second Knobs/title cohort can be present without making
the older one the automatic current revision. EDIT then SEL arms the
existing replacement confirmation; the second SEL starts verification
of the selected earlier archive, not the newer one. The same real
non-applying Parts parser, exact v4 pairing, title observer and native
CRC reread validate that selection. The actual Previous recall pins
the verified Knobs locator rather than trying newest first; mismatched
bytes cannot be replayed, and the ordinary completion cue must agree
with the verified generation, Parts CRC and row pairing.

The fixture starts a new compiled host on the full A+B writer pack.
It explicitly opens A with its exact earlier generation and Cutoff,
then tests both actual interrupted B snapshots: Current refuses; the
owner can deliberately choose verified Previous on the same guide.
A valid but wrong old title (unchanged whole-WAV CRC) refuses A; the
same pack can still open exact B through Current. No card writes or
implicit fallback occur. This checks the exact native project file
and retained Buddy revision, **not independently retained historical
native audio**. Ordinary PCM or an active Sample Flip can have changed
before first inspection while the native file and sidecars are intact.
A later release control must retain expected PCM identities or say
the audio revision is unverified; the existing offline
recover-previous-copy path proves separate-copy/remap with trusted
retained bytes. Real native historical-file retention, keep-name saves,
assigned takes, prior live RAM, concurrent-editor leases, production
format and memory budgets and physical verification remain open.

## Normal SAVE retains the existing song name

The earlier append experiment required an explicit rename and a
capability probe before confirming SAVE. A normal SAVE on the inspected
named song instead needs to freeze the existing verified title and the
live Buddy snapshots in the same user gesture. The test-only successor
captures that known title before calling the ordinary snapshot path,
then performs the prior cohort/reference preflight and fresh capability
probe; there is no extra player rename, editor or separate probe action.
Only the same native project bytes are admitted by this experiment.
After the verified native result and both real Buddy writes, the
ordinary guarded title writer appends the same name with the next title
generation. This intentionally costs a third fresh PCM address: the
new title's independently verified core CRC distinguishes a complete
keep-name revision from the interruption before its title write, even
though both names display identically. It cannot rotate or overwrite
the only retained complete revision. Two fresh safe addresses do not
suffice for this candidate.

The actual saved AA → AA writer media is used by fresh Songs hosts.
Current must open the second performance and Previous the first only
on an explicit confirmation. Both actual incomplete same-name cuts
must refuse Current, even when the older AA title is visible; Previous
can restore the verified earlier performance. The focused cases also
verify exactly one fresh probe and one native request after SAVE, a later
live Cutoff edit not changing the frozen revision, and two-address
refusal without any native request or Buddy write. The release still
needs production integration, real native SAVE support on the daily Rhythm
build and proof of original native/PCM identity, assigned takes,
recovery on physical media and all other boundaries above.

## Candidate native retention copy probe (not a SAVE)

An independently retained previous native file is required before a
changed-native save can replace the live slot. The MIDI file map lists
project writes (type 3), but the default linked SyntheticCard accepts
only type 5 sample publication. Do not infer native retention from that
stand-in. The separate disposable
[native_retention_probe.py](../tools/emulation_dashboard/native_retention_probe.py)
reuses the file service on an exact pinned 7474 app and synthetic NOR,
building its own one-project seed. It refuses incomplete or duplicate
directory evidence, any occupied destination, wrong source bytes or
CRC, then tries one type-3 copy to the empty second project slot. It
checks the entire source/destination file bytes and seed PCM through
the service; only a fresh guest on the exported new SD can report
cold copy verified. The original seed and NOR hashes must stay intact.
It sends no Program Change or panel/native SAVE, accepts no real card
image and never retries a refused write. This is a capability probe,
not an integrated retention or live-state-continuity proof.

With Renode and the prepared stock guest, run from the repository:

```sh
python tools/emulation_dashboard/native_retention_probe.py --stage /path/to/prepared-7474 --out build/new-native-retention-probe.json
```

Use a new output path; the probe reserves it exclusively. Synthetic
self-checks cover a simulated copy, source/PCM preservation, warm and
fresh-reader exact bytes, refusal, occupied slot, wrong source CRC,
duplicate/incomplete directories and preservation of a complete SysEx
when pacing USB transfers. Use `--control-wav` on a **separate** new
synthetic image to test the same block transport against a normal PCM
write, or `--pace-packets 16` to service the simulated USB endpoint
between groups without changing file-protocol framing. After an attempted
write, even an unacknowledged one, audit the independently booted exported
SD for the original native/PCM bytes and any partial destination; never
retry the same uncertain slot.

The first actual 7474 run in Renode 1.17.1 accepted session and project
write header but the first 8192-byte transfer had no qualifying ACK.
A second, independent unpaced **type-5 PCM control** accepted the same
header and also went silent at block 1. The exported control image's
fresh guest listed only the original project and PCM; both matched every
expected byte and the target was not listed. This points to a shared
large-message transport/timing limitation, not proof that type-3 writes
are unsupported. It is not evidence of any physical SD failure or native
SAVE support. A separate fresh seed with 16 USB-MIDI events per paced group passed:
the real guest acknowledged all 21 data blocks, CRC and filename.
A fresh Renode process on the independently exported SD listed project
0 and project 1, both exact copies of the 169092-byte synthetic native
file (SHA-256 `99175cfe86b83ea3b669e8325c2a1c5b19e5f63720fa4e715c128ba8136ceb8f`).
The seed PCM matched too, and the input SD/NOR hashes remained intact.
[Recorded guest proof](rhythm-native-retention-7474.json). This supports
a separate native-file retention route in the emulated stock guest,
not live native SAVE, an active-state preservation guarantee, or
restoration of independently retained historical sample bytes.

## Retain exact native file before negotiating the next SAVE

The ordinary same-name SAVE previously proved only the three Buddy
archives and sent its native request while no old native copy existed.
The next isolated FM-1 host adds a retention gate **before** its fresh
native READY request. The existing preflight and non-applying prior
cohort verification stay in control of the original frozen Buddy
snapshots. The last old-native read is captured byte-for-byte and must
match the exact inspected file, with a sealed project inventory. A
vacant project address is selected; a strict fresh complete re-list
must still match the prior directory before the first write. The new
type-3 stream writes that one fresh locator only, using 21 checked
blocks, verified CRC, and a deterministic generation-bearing name.

After the rename ACK it re-lists, requiring exactly the prior directory
plus the expected new locator. Both old source and new target must be
read independently, in order, and match the original bytes and CRC.
Only then may the already-frozen transaction seek a fresh native READY.
No Program Change, Buddy write or native SAVE request precedes the
retention proof. A refused write, occupied destination in the fresh
listing, modified source or backup during reread, lost context or
incomplete directory refuses without dispatching native SAVE. The
candidate still refuses a changed native result after dispatch; even
then the independently verified earlier copy is left intact. It is
not yet a complete changed-native writer or an automatic rollback.

The copied host uses a synthetic type-3 responder for the compiled
FM-1's stream, explicitly distinct from the real 7474 disposable
copy proof above. Large host-only buffers are not a firmware memory
budget. The reserved project filename is an experiment, not an assigned
production storage format or a Previous selector. Protected backup
catalogue identity, independently retained old PCM and takes, concurrent
editor exclusion, available media space, non-disturbing guest session
continuity and real daily firmware native SAVE remain open. In
particular, a fresh directory check cannot prevent an unobserved
external change after it completes.

### Release blocker: native live edit continuity

A separate real stock 7474 Renode guest, using the exact same synthetic
seed and the existing native fixture state observer, reproduced a
critical problem. Boot was pack 2, slot 0, stopped, live step 6 off,
level 100. A real panel pad edit turned step 6 on. A read-only complete
pack-directory session returned the expected single pack, but the
same live state observer then reported step 6 off, with pack, slot,
transport and level unchanged. The original SD bytes stayed intact;
no copy or native SAVE was attempted. A fresh independent guest then
isolated OPEN (03 40): pad edit left step 6 on, a 500 ms no-action
control kept it on, the open ACK alone reset it to off **before any
directory, read or write command**, and close left it off. Again the
pack, slot, stopped transport and level did not change and the seed
hash stayed unchanged. See the
[recorded guest observation](rhythm-retention-live-state-7474.json).
Do **not** enable this pre-native retention sequence on physical units
just because the compiled writer gate or actual cold copy passes. The
file session may lose unsaved native edits. The native extension must
preserve the native live store while retaining/validating the prior
file, or establish a durable retention before edits with a safe
identity/validity mechanism, and prove a real edited native SAVE after
that flow. No claim is made about the owner's physical SD card.

### Positive control: retention before live edits

In a new disposable 7474 guest, the paced type-3 copy retained A at
project slot 1. A second guest on the exported image independently
verified both A files and the PCM before editing slot 0. A pad press
made step 6 active; CC29 requested Level 83. There was no file-service
session between the edits and the two panel SAVE presses. The live
observer retained step 6 and reported Level 83 after the confirmation.
Neither press produced unsolicited USB traffic in the sampled phases.

A third independent guest on exported post-SAVE storage read the exact
169092-byte new native file from slot 0, with step 6 active and Level 83
(SHA-256 `1673bebe5472175457ae02f645a5cac9d635efa7bbb3dc293b1440455d86447d`).
Slot 1 retained the complete original A and the seed PCM was unchanged.
The source and intermediate images were unchanged. The initial live
state after the third boot was still the old seed state, so this is
cold **file** readback, not proof that the player had opened B.
[Recorded control](rhythm-retention-before-edit-7474.json).

The reproducible dashboard probe `tools/emulation_dashboard/native_retention_save_probe.py`
uses the pinned synthetic app/NOR, creates every card itself, and tries
an additional explicit cold guest selection of old A and new B after
independent file verification. It does not use a physical MIDI port or
accept an owner's card image. The strict pre-arm Level-83 observer
refused on a repeat even after 1000 ms extra guest time (live step 6
was still on; the Level store was still 100).
[Strict observer receipt](rhythm-retention-before-edit-level-observer-7474.json).
The observer is therefore recorded without claiming
that the CC has reached the saved store before SAVE; the exact 83
value must be observed after confirmation and in the cold file.
File readback and actual selection are
separate receipts; neither is a transaction-specific native completion
message. The experiment does not show that a retained copy remains
valid across arbitrary intervening changes, or that file service is
safe while native edits are live. The integrated FM-1 transaction and
production guest extension remain blocked on those guarantees.

The corrected repeat again produced the same B hash and exact retained
A and PCM. Explicit cold PC1 displayed slot 1, step 6 off and Level
100. PC0, observed after 1000 ms, still reported slot 1 with A's data;
the probe exited nonzero rather than scoring cold selection as passed.
[Repeat and selection receipt](rhythm-retention-before-edit-cold-select-7474.json).

A separate diagnostic preseeded the disposable card with two distinct
project files (not a retained-copy or SAVE test). Four explicit PC
requests, 1→0→1→0, with five seconds of guest time per request,
repeatedly applied the expected step 6 and Level data. However, the
existing read-only slot observer remained at **1** after PC0, even
though step 6 and Level matched the contents of file 0. The exact
selection state is therefore unverified: content observations cannot
substitute for a trustworthy applied slot identity. The observer may
be stale or observe a different native field; this is not evidence that
stock hardware fails to load slot 0. [Independent selection control](rhythm-retention-guest-select-control-7474.json).
Do not weaken the identity assertion or infer native SAVE authority
from either the request or the observed pattern data.

The independent passive observer follow-up isolated the identity mismatch.
The existing fixture reads a static word through `P+0x44`; the native
SAVE experiment already uses the index-11 selector of that observer.
In a private copy of only the passive fixture, compare both checked
buffer entries and the flag bit that selects one. With PC1 the entries
are `[1,0]`, flags `5` (bit 11 clear), selected slot 1. With PC0 the
entries remain `[1,0]`, flags `2053` (bit 11 set), selected slot 0.
All four 1→0→1→0 transitions and three observations per request match
selected slot, actual step/level data, stopped transport and idle native
operation phase; the input synthetic SD remains unchanged. The previous
slot-1 observation at PC0 was the stale half of the observer, **not** a
failure of the stock native project load. [Selector-aware passive receipt](rhythm-retention-guest-observer-selector-7474.json).
The shared fixture was not changed while its native SAVE owner is
working; the correction is a read-only diagnostic, not an unsolicited
completion beacon or an authorization to trust an arbitrary PC request.

## Changed native result: verify retention before Buddy publication

The isolated host of the retention gate deliberately refused an actual
changed native result even when it had retained A. A new opt-in successor
exercises the real existing archive writers but a deterministic synthetic
native peer. Once the transaction-specific native response and independent
B readback have both matched, it still does **not** start writing B's
Buddy archives. It re-lists the project directory, requires the exact
prior inventory plus its same reserved A locator, reads A byte for byte
against the frozen source buffer, then independently re-reads B against
the reported native CRC. It closes the reads before the existing post-SAVE
reference scan. The prior Parts, Knobs, and title are still reread, and
A's title is checked against the original A native CRC, not the new B
CRC. Final allocation requires the verified post-result retention gate.

The actual archive writers on the isolated host now publish three fresh
B files, with generation 2, distinct Parts, captured knobs, and the same
song title bound to the new B CRC. The existing A archives and A native
copy are untouched. Modified A, wrong retention locator, a substituted B
during the source re-read, or altered old Buddy archives refuse all new
Buddy writes (the native result may already have persisted, so the overall
SAVE is not complete). The old gate's unchanged-native behavior and
refusal controls remain unchanged. These checks use the actual compiled
FM-1 writers against the synthetic peer, not production firmware.

This does **not** publish a persistent retained-native locator binding for
historical Open, establish exclusive ownership against an editor after
the final read, preserve old ordinary PCM after independent replacement,
or make the pre-native file service nondisturbing on a player's live
edits. A native-completion capability on supported daily firmware remains
necessary. Retention for a third changed revision must preserve A and B
until C's publication actually completes; preparation alone cannot retire
Previous. The existing physical verification remains separate.

## Retained location survives a changed native commit

A native backup name can be an address, but the exact old native bytes
and old managed archive pairing still establish the revision. The first
readable 39-byte candidate name was not usable on stock 7474: a synthetic
rename returned no ACK, and both warm and fresh cold directory scans
reported the FAT short alias `01_CBR~1`. Source, retained native bytes,
PCM and seed remained intact. [Long-name refusal receipt](rhythm-retention-locator-long-name-7474.json).
A separate stock guest accepted 27-, 21- and 14-byte compact names. Each
was ACKed and listed exactly on warm and independent cold reads, and all
three retained files, the source and PCM read back byte for byte.
[Compact-name transport receipt](rhythm-retention-locator-compact-name-7474.json).
This proves filename transport, not a whole managed SAVE or production
format assignment.

The next opt-in temporary writer uses the tested 27-character address:
`NN_R1` + 18 uppercase unpadded Base32 symbols + `.ncs`. `NN` is the
actual zero-based retention slot, `R1` is the experimental version tag.
The canonical 11 encoded bytes are big-endian context (3 bytes:
pack 5 bits, source slot 6 bits, generation 7 bits), old native CRC32
(4 bytes) and old title **core** CRC32 (4 bytes), with unused top bits
zero. Only SD packs 1–31, distinct source and retained slots 0–63, and
prior generations 1–127 are supported. No additional PCM slot is needed.
The real old title and native CRC are already checked by the prior-archive
gate; the candidate name is written and reread before native dispatch.

A separate fresh compiled verifier derives the expected location from
the prior Parts/Knobs/title files, requires exactly one canonical matching
slot/name, then checks independent native file length/format/CRC, the
old title's actual pack/slot/generation and core CRC, and the prior Parts
and Knobs v4 binding. A duplicate matching location refuses even if both
contain the same project. Missing or renamed backup, substituted native
bytes, wrong pack/source/generation/Parts slot, missing archive, and a
valid-but-different title with equal whole-WAV CRC all refuse. Actual
writer data is tested before native result and on the two captured
interrupted archive writes as well as the fully published changed B.
A fresh compiled Current reader also explicitly opens the actual changed
B native bytes and generation-2 Buddy files with the expected cutoff,
without changing the retained A or either set of archives.

The verifier only establishes a readable persistent A location. It does
not select it, restore native content to the original project slot, or
apply A's Buddy archives on top of live B. Those actions require explicit
Previous Version confirmation, applied-project validation, full parsers
and non-disturbing safety guarantees. The controlled writer still is not
safe to deploy on daily firmware when the player has unsaved native
edits; exact filename transport does not change that blocker.

## Explicit Previous on a distinct retained native slot

The next opt-in reader exercises the existing Songs Previous gesture
on actual changed-native B writer media, with the retained A record
in a different physical project slot. Before that gesture, B is the
current inspected song, and the saved A archives refer to the original
logical song location, not the retention slot. The two confirmations
first verify the exact prior Parts, Knobs, title and uniquely matching
canonical retention locator, plus complete old native bytes. The
initial narrow fixture requires identical native sample reference sets
and no assigned takes. It does not establish historical PCM identity.

Instead of silently applying A's Buddy data to B, the temporary host
then gives a manual guide to the retained native project (physical
slot 1 in the test; logical song slot 5). No automatic Program Change
is emitted. A wrong reported slot cannot confirm. Once the owner
selects the retained project and confirms, the existing guide reads
fresh settings for the expected pack, and the independent native file
read must match every previously verified retained byte while stopped
and bound to the selected physical slot. Only then does the existing
cold-managed replay apply the exact older Parts/Knobs using a separate
logical archive namespace for this one read. The full replay guards,
part generation/CRC, knob version and old native CRC remain in force.
The compiled synthetic peer drives the manual selection; this is not
an observation of physical hardware or an automatic native load proof.

The actual test reopens A's two notes and cutoff at generation 1 after
this selection, verifies the `Previous version opened` receipt, then
reopens B's generation 2 on a fresh host using unchanged native and
archive files. No card write or outgoing PC occurs. A Save gesture on
the retained historical view makes no Buddy archive write, and the
prototype guards Buddy SAVE entrypoints while this view is active.
Cancellation, a missing or duplicate locator, a wrong slot and a later
replacement of the retained bytes all refuse historical application.
The old same-native Previous regression remains unchanged.

This is a temporary reader, not a release-ready read-only native mode.
It cannot prevent someone pressing the stock Rhythm's Save on a backup
slot, preserve the historical sound if an ordinary referenced sample
was replaced, or safely retain native edits across a new file session.
Those constraints and the supported daily native SAVE completion
capability must be resolved before enabling the integrated workflow
on hardware. A separate third-revision test must protect both current
and previous data during preparation and publication.

## Third revision: append rather than retire the previous revision early

A two-revision SAVE is not sufficient. The previous A must remain
recoverable while preparing the next B backup for a third changed
revision C, including when the player cancels or loses power. The
ordinary Parts and Knobs writers normally rotate their two files.
In the isolated C successor, a strict inventory must have both prior
generations in every archive family; the current B title, Parts, Knobs
and native bytes are independently verified. A new vacant native
project receives B's canonical generation-2 locator while A's
retention slot and existing archives remain untouched. Only three
fresh unreferenced PCM addresses may receive C, never either older
Parts/Knobs slot. The existing writer publishes generation 3 with its
matching native CRC and unchanged song name using those fresh addresses.

Actual compiled host runs start from actual A/B writer media and a
new, distinct C draft. Before C's native request, a fresh compiled
locator verifier can still verify A and newly retained B. The same
prior cohorts verify in both actual interrupted C archive images
(after Parts and after Knobs) and the completed C image; A and B stay
byte-for-byte unchanged, and the new Parts, frozen knobs and title
match C. Cancellation with READY withheld leaves both prior archives
and retained native locations intact and sends no native SAVE request.
No vacant native project, or only two fresh PCM slots, refuses without
reclaiming or overwriting either prior version. These are separate
fresh compiled hosts per revision, not yet a continuous warm-session
three-SAVE rehearsal. The third-generation Current reader and explicit
Previous B plus later safe reclamation are separate work; never reclaim
A merely because a C draft or new B locator exists.

### Real stock 7474 rolling copy and live-state boundary

Two independent disposable guest copies retained B beside A: all 21
paced blocks and canonical name succeeded, and cold file audit matched
B at source 0, A at retained slot 1 and B at new retained slot 2, plus
PCM. However, the first audit's file service left live step 6 off even
though saved B retained that step (Level 83); the strict pre-edit guard
stopped before C editing or SAVE. [Rolling copy and live-state receipt](rhythm-retention-rolling-copy-7474.json).
The second run explicitly selected A and then B after the audit using
the selector-aware passive observer: B's actual loaded slot 0, step 6
on and Level 83 were verified. Its subsequent pad edit did not change
that step from the newly selected view, so again the strict guard
stopped before any claimed C edit, cancel, or native SAVE.
[Rolling reload control](rhythm-retention-rolling-reload-7474.json).
These are real rolling retention and reload proofs, not yet real
stock C Save/cancel proof. A backup/file check alone does not prove
the player can now edit the intended live project, and no session
should be opened after those edits before native commit. The sole
historical native backup also cannot be considered protected when it
is the selected stock project; restart/reconnect and native panel Save
on that view require separate release acceptance and enforcement.

### Independent stock C edit and cancel/commit proof

A fresh edit boot of the prepared synthetic bytes (no file session or
PC after boot) verified B active, but pressing the already-populated
step 6 did not remove it; the guard still refused the next SAVE.
[Edit-gesture control](rhythm-retention-rolling-edit-refusal-7474.json).
The final control instead observed and pressed a distinct blank step 7
in a separate isolated passive fixture copy. The prepared card was
preseeded with the exact same A, B and B-copy layout and compact names
as the earlier independently verified stock file-copy run, not
claimed to be the same exported SD image. One independent guest
cold-audited the layout; the edit branches each used a fresh boot with
no file session or PC before editing. The new step 7 registered while
step 6 remained active. Closing the canceled branch without panel SAVE
left the saved B source, both retained native files and PCM exact on a
separate cold read. In the complete branch, two ordinary stock panel
SAVE presses saved step 6 plus step 7 and Level 65; the independent
cold file had C hash
`056ce244b7b9a3af0aaf7d345f5875bb8060b36da7fe3d4fc57cd296c64b0f8b`,
and both retained A and B plus PCM were byte-exact. The input synthetic
storage remained unchanged. No spontaneous native-completion USB reply
was observed. [Real stock rolling cancel/SAVE receipt](rhythm-retention-rolling-cancel-save-7474.json).
This verifies the native-only cancel/commit branches on prepared
storage; it is not a combined managed Buddy transaction or physical
dock proof.

### Historical native SAVE is not protected by the Buddy-only guard

Another disposable 7474 control selected retained A at physical slot
1 using the selector-aware stopped observation, added blank step 7,
and sent the actual stock two-press panel SAVE. The independent cold
read proved that A's saved native bytes had changed (step 7 on, hash
`7296dda024a93d6adc1dfb6c334bde8a75de920aace7e4ee23301b47a12588f4`),
under the same retained filename. B source, B backup, PCM and original
synthetic seed stayed exact. [Historical native mutation receipt](rhythm-retained-native-panel-save-7474.json).
This is not a report of damage to an owner's card. It does establish
that the sole native backup must not be the writable historical
selection in a release. Retain an independently verifiable source
outside the audition project's writable pad or implement genuine native
protection; test restart/reconnect recognition and refuse mixed or
implicit Buddy publication. A separate disposable audition slot is a
candidate, as is a protected native container. Neither is yet proven
or size/capacity checked. Do not label the temporary Previous view as
native read-only.

## Cold Current C and explicit Previous B across interrupted C

The isolated three-revision reader now requires unique contiguous
locations across the actual Parts, Knobs and title families. Current
means the highest observed generation has all three exact files and
matching native bytes. Previous is an explicit choice. If a changed
native C has already persisted but no new Parts file exists, the
intact latest B title binds a different native CRC instead of naming
C. The reader refuses Current, and may offer that exact complete B
only if its unique retained locator and old archive cohort verify. If
C's Parts or Parts+Knobs exist without a completed title, Current
likewise refuses; B remains the explicit Previous. A canceled C
preparation without native commit leaves the original B Current and
A Previous, even when there is a new B retention location on disk.

With actual writer outputs, a fresh compiled Current reader opens C's
generation-3 notes and frozen knobs. For completed C and all three
real writer cut images (before C Parts, before C Knobs, before C title),
explicit Previous verifies B's logical archive identity and retained
physical project slot 2, asks for manual physical selection, then
re-reads exact native B before applying generation-2 Buddy data. The
preparation-cancel branch opens B as Current and A as Previous. A
substituted retained B or duplicate matching locator refuses before
any prior Buddy application. No outgoing PC or media write occurs.
This is the synthetic compiled-host proof of the rolling selection
contract, not a claim that the sole retained project pad is protected
from native stock SAVE. The authoritative historical protection,
nondisturbing native completion, safe reclamation and physical testing
remain separate release conditions.

### Real stock 7474 authoritative source protection

A disposable stock 7474 guest accepted an unused type-5 PCM slot containing
a canonical silent mono WAV with a separate `cbnt` chunk holding all
169,092 native A bytes plus pack/source/generation, native CRC and prior
title core CRC. The 173,964-byte candidate was transferred in 22 paced
blocks, with header, block, CRC and name acknowledgments, then storage was
exported cleanly. A new guest read back the exact container, editable A
project, current B and ordinary PCM. A further fresh guest selected the
editable A copy, added step 7 and executed the two stock SAVE presses.
On a separate cold boot, the editable native file had changed, while the
authoritative container, B and ordinary PCM were all byte-exact. The input
synthetic media was unchanged. See
[protected native source receipt](rhythm-protected-native-container-7474.json).

This is not a production archive format, supported native save command or
physical powered-dock result. In particular, a PCM slot is itself mutable
through the sampler and file service; its ownership, absence from all
native sample references, capacity, independently checked content and
failure-safe restore lifecycle need to be enforced before release.

### Isolated compiled FM-1 writer gate

The protected source is written using the real compiled file-transfer
path in a temporary host extension, before the simulated native SAVE
request, with a fourth fresh PCM slot reserved alongside the three
normal Buddy files. A repeated directory scan rejects a newly occupied
target. The writer verifies the exact container and name before native
dispatch, and rereads it after the native result and before the new
Buddy commit. The older Parts, Knobs and title remain unchanged. See
[test host gate](../tests/linked/test_managed_protected_native_container.py).
The test peer is synthetic; the actual stock transfer and cold
protection proof above is separate. No change to the shipped firmware,
production handshake, or module binaries is made here. A cold resolver
and safe restore to an independently editable pad still need proof.

### Cold protected-source resolver (test only)

A fresh read-only C peer consumes actual writer-produced Parts, Knobs,
title and protected-container bytes, without a connection to the native
project pad. The earlier native-locator resolver refuses an altered or
missing audition pad. The new peer still resolves the exact old source
when that independently named container and the old archive cohort
verify. A canonical envelope binds pack, logical source, generation,
native byte count and CRC, and the prior title record-core CRC; it also
checks the actual native structure, exact silent sample tail and prior
archive pairing. Corrupt, missing, ambiguous, truncated, overlong,
wrong-context and same-whole-CRC substituted title cases are refused.
See [cold protected source test](../tests/linked/test_managed_cold_protected_native.py).
This only proves the read-only candidate binding. It does not apply Buddy
or native state and does not recreate the disposable audition pad.


### Stock 7474 fresh-pad restore from protected source

A separate disposable guest fixture started with current B, an edited
audition A, and the independently retained type-5 container. The host
read and checked the container, extracted the exact native A payload,
confirmed an empty project directory slot, then sent 21 paced type-3
blocks. Header, blocks, CRC and name all acknowledged. A clean export
and separate cold guest gave the same A bytes in new slot 2, without
altering the edited pad 1, current B, ordinary PCM, or protected container.
A further fresh guest, with no prior file-service session, selected B,
edited A, recovered A, then B by normal Program Change and confirmed
the active selector, drum steps and level at each stop. See
[stock fresh-pad restore receipt](rhythm-protected-native-restore-7474.json).
This is actual stock guest transfer/select evidence on synthetic storage,
not a combined FM-1 production restore or native SAVE confirmation.

### Temporary FM-1 historical restore gate

The isolated host successor resolves a protected source rather than
trusting the edited old native pad. It asks for explicit confirmation
before reconstructing A in a new empty native pad. It re-lists and
rereads the protected file and repeats the native directory before
writing; it refuses a renamed, duplicate, corrupt or newly occupied
candidate. After exact native transfer and fresh directory/readback,
the protected source is independently re-listed and reverified.
Only then does it guide explicit selection of the fresh native pad,
verify that pad again, and apply the original logical source's Buddy
Parts and Knobs. The old edited pad is not overwritten; Current B
remains independently readable. No automatic Program Change occurs.
A same-name silent PCM without the private chunk is not historical
evidence, and does not disable opening an intact Current revision.
See [test-only compiled restoration](../tests/linked/test_managed_protected_restore.py).
The host buffer is not a device RAM design. Permanent archive ownership,
historical sample identity, restore reclamation and production native
SAVE completion remain unproven.


### Native transfer memory boundary and bounded restoration spool

The FM-1 track allocator has 383 pages of 128 signed 16-bit samples:
98,048 bytes **in total**, before recorded takes, sequencer notes, and
other leases. A 169,092-byte RUSE project cannot fit uncompressed.
The earlier host-only array therefore does not establish device
feasibility. Read-only 7474 guest controls with nonzero native read
addresses 1 and 2 each echoed the address in the header but returned
blocks 1–21, the complete exact 169,092 bytes and whole CRC. A small
PCM read with address 1 likewise returned the entire exact 9,644-byte
file; the synthetic SD input was unchanged. See
[range-address receipt](rhythm-native-range-read-7474.json). Those
particular request addresses do not implement partial/range reads.

The isolated [leased RLE spool](../tests/linked/native_archive_spool.h)
streams literal and repeated-byte runs into actual free track pages,
uses a small state structure, checks exact native byte count and CRC,
and rewinds for independent readback and native upload. The compiled
[historical recovery test](../tests/linked/test_managed_native_pool_spool.py)
replaces its 169,092-byte native reader buffer with this spool. The
actual sparse writer fixture compressed to 2,693 bytes in 11 pages;
native readback and Buddy notes/knobs still verified, with all spool
pages returned. The [allocator control](../tests/linked/test_native_archive_spool.py)
tests exact repeated replay, exhaustion even with an entirely free
device-sized pool on an incompressible stream, preserving marked take
pages, wrong CRC and interrupted input. Capacity failure never evicts
a take or pretends that a partial source is valid. In the compiled host,
forcing all but four free pages to be occupied during the protected
source read refused before the native write, returned its own leases,
and preserved all simulated take-page allocation marks and sentinel
bytes. Cancellation and transport Start after the native header also
returned the spool leases without publishing the new native project.

This is conditional feasibility for the restored **sparse** test
project, not a promise that arbitrary dense native songs fit, and not
yet a production writer/reader or device build. A native-side exact
copy/snapshot or documented bounded access mechanism is preferable
for the full capacity contract.

### Conditional bounded protected SAVE without premature audition allocation

The same spare-page spool may hold the independently read old native
source in the test writer, rather than a full native-size host array.
This successor writes and verifies the authoritative A container first,
then re-reads the source native A before issuing a fresh native SAVE
request. A changed source refuses before dispatch. It does **not** create
a writable native audition project during ordinary SAVE: a fresh native
pad is only needed if the player later explicitly restores Previous.
This reduces needless native project slot consumption. After the real
peer result is simulated, the host re-reads the changed source B and
the retained A container before releasing the native spool and publishing
the new Buddy revision. Missing READY or corrupt post-result retention
refuses publication and returns the leased memory. The focused
[test writer](../tests/linked/test_managed_protected_save_spool.py) uses
actual A and B writer bytes with the synthetic peer and the real host
page allocator. Sparse capacity is conditional. The earlier stock
file-session disturbance still blocks production use of pre-native
read/snapshot on a live edit; no new native command or device deployment
is proved by this route.

### Protected source ownership and raw-copy portability (candidate)

An otherwise exact protected PCM must remain absent from **all** saved
native projects' base sample slots and active sample flips. The
[test-only SAVE owner](../tests/linked/test_managed_protected_native_ownership.py)
resumes a complete sealed pack-reference scan after the authoritative
container and old native source verify, before negotiating fresh native
READY. It checks again after the native result and at the final Buddy
allocation. A different native project referencing that slot during
preparation refuses native dispatch; if the new native file, or another
project, references it after native commit, the new Buddy publication
refuses rather than claiming a complete song. In-place changes to another
project are detected by scanning its actual file, not by filenames alone.

The [bounded historical restore owner](../tests/linked/test_managed_protected_restore_ownership.py)
similarly checks all native references before offering an empty pad,
after explicit confirmation, and again after exact target readback
and protected-source verification. Late conflicting reference after
a native copy can leave that new disposable native file, but no older
Buddy performance is applied. These are scans, not a native or
concurrent-editor lock. A real extension must enforce the lease.

The [opt-in playable-name filter](../tests/linked/test_protected_native_playable_filter.py)
reserves canonical Candidate Native PCM names for projects 01–64,
generations 0001–0127, even when the file's private chunk has been
stripped. Ordinary lookalikes remain playable, and the raw inventory
still owns the hidden slots. This is a copied test firmware classifier,
not a reserved namespace in the shipped FM-1 or bridge.

A raw synthetic pack-folder copy preserves the protected source along
with every PCM and native project byte, and the independent resolver
can read the copy after the original source is removed. A same-name
normal silent WAV without the private chunk cannot recover Previous.
This is raw-copy evidence, not verification that Components or Kiln
preserves or restores the candidate private chunk. Existing production
backup formats do not promise this experimental native archive.

The ownership checks do not yet certify the **historical sample audio**:
a saved sample's bytes may be replaced in place while its native slot
and name remain the same. A full previous-version contract must bind
the exact sample/flip/take identities at the original revision's
publication and keep those bytes or explicitly report them missing.

### Candidate editable audition reuse across cold hosts

A restored native audition now has an isolated, role-specific 27-byte
`A1` locator (same compact context/native/title identity encoding as
the earlier `R1` retained locator, but not an authoritative source).
The [candidate reuse reader](../tests/linked/test_managed_native_audition_reuse.py)
first verifies the protected container, then scans all native audition
candidates. Each possible reuse is read and byte-compared with the
protected source through the bounded spool. Exactly one match can be
offered for explicit physical selection without another native write.
Two exact matches refuse as ambiguous. An edited audition stays
unchanged; a new empty pad is offered for explicit confirmation only
when another safe location exists. A pad which appears empty in the
native directory but has a same-project orphan Parts, Knobs, Title,
bridge or protected Native family is not free, including malformed
entries. Re-list that ownership before writing or applying.

This is a test-host lifecycle proposal, not automatic device selection,
garbage collection, or recovery of historical PCM/takes. The separate
authoritative container, not the editable audition, remains the source
of truth.

### Original-publication PCM receipt (candidate v5)

A later scan of the current pack cannot certify earlier sample audio.
The [original-publication writer experiment](../tests/linked/test_managed_original_pcm_identity.py)
therefore captures the complete deduplicated set of base and active-flip
PCM slots from the verified native-result RUSE, **before** the original
Buddy revision is published. The real file reader verifies ordered bytes,
transport CRC, size and mono 16-bit PCM structure. Five leased 256-byte
pages hold a canonical 16-byte reference bitmap and 128 size/CRC-32 pairs;
unknown/missing/reserved references cannot be certified, and unreferenced
records must be zero. The candidate Knobs v5 chunk extends the v4
Parts/native/title binding with this 1040-byte table and a four-byte CRC
over the pairing bytes and table. It fits in the existing single 8 KiB
Knobs block even with all 81 knob rows; no additional PCM slot or
unaccounted-for large buffer is needed for the receipt itself.

The previous managed-Parts v3 intent marker is retained: an interrupted
Parts-only revision cannot enter the legacy automatic recall path. The
canonical protected Native namespace and private cbnt chunk are not
certified as playable sample audio.

The compiled writer re-reads every listed dependency before publishing
the title; a same-name, same-slot WAV with changed bytes during that
interval refuses title publication and reports an incomplete revision.
The [independent cold receipt peer](../tests/linked/native_pcm_receipt_peer.c)
uses the saved writer bytes and the actual RUSE/PCM observers. Original
base and active-flip files pass; replacement or missing PCM, a tampered
receipt and omitted references refuse. The [compiled Current Open
experiment](../tests/linked/test_managed_original_pcm_open.py) reads that
same original writer's candidate v5 files after a fresh host boot,
checks their full native PCM references against the receipt, and only
then permits the real Parts/Knobs recall. Interrupted Parts-only media
without Knobs or Title remains parked on native project selection.
Same-name replacement does not
apply the Buddy performance; legacy v4 never gains a v5 guarantee from
a later successful scan.

This is a checksum-and-size identity receipt, not an archived copy of
the audio or a cryptographic proof against deliberate CRC collisions.
It does not recover replaced WAVs, certify assigned Buddy takes, provide
an atomic native filesystem lock, or yet connect this v5 reader to
the protected Previous restore/second-revision writer. The cold peer's
fixture reads are bounded, while the compiled reader streams direct PCM.
No production version assignment or hardware SAVE route is implied.

### Real stock 7474 post-native receipt handoff

The [stock receipt handoff](../tools/emulation_dashboard/managed_receipt_guest.py)
runs the actual compiled candidate v5 writer against the **unmodified
published 7474 guest's real file service**. It generates a fresh synthetic
FAT card, selects pack 7 slot 5, adds a native step and changes the level
to 83, explicitly presses the two stock SAVE panel events, and reads the
exact native result (CRC `8912a391`). No owner's card or physical device is
involved.

This is deliberately **not** a stock native SAVE command: the manual
native SAVE is completed *before* starting the compiled host transaction.
An external lab observer injects the candidate READY and terminal result
only for this already-saved exact project; the stock guest receives none
of the experimental command-13 frames. All file-service messages during
the candidate host operation (135 frames, including opens/closes) went to
the real guest; the performance and settings traffic stayed with the
stand-in. Host reported complete with all five receipt pages released.

| Actual archived file | Bytes | Whole-file CRC-32 |
| --- | ---: | --- |
| 02_CB Parts 06-0001.wav | 4998 | 27f4717e |
| 03_CB Knobs 06-0001.wav | 5948 | 28ead054 |
| 04_CB Title 06-0001.wav | 4932 | 623dbf06 |

All three files were independently read through the real file service and
matched the cleanly exported SD byte for byte. The control project and all
three original PCM files also matched; the seed and exported images were
not mutated by subsequent inspection. The independent receipt verifier
passed on the exported bytes, then a fresh compiled FM-1 Current Open
applied the saved two Buddy notes and cutoff, using those same actual guest
files, without writing. [Recorded stock guest receipt](rhythm-managed-receipt-handoff-7474.json).

**Remaining native blocker:** the passive observer measured step 6 on
immediately after manual SAVE, but off after the subsequent stock file
read, even though the saved file still contained the step. This repeats
the live-store disturbance on the actual 7474 guest; do not present this
as uninterrupted live playback or repair it by blindly reloading a live
owner's song. A real native completion/lease and safe live-store policy
are required before enabling one-gesture SAVE on the instrument.
Neither the actual dock nor Previous v5, assigned takes or full preserved
historical audio are verified by this experiment.

To repeat, use the previously described exact stock stage and the linked
host dependencies. The default builds a private copy of the passive
selector-aware fixture from the checkout without changing the shared
server, or provide an existing passive server using
`--observer-server` (not the private command-13 build).
```sh
python3 -B tools/emulation_dashboard/managed_receipt_guest.py \
  --stage "$stage" --renode "$renode" --output "$new_receipt"
```

A separate repeat through the repository CLI (same-session audit route)
reached the same successful
managed writer state (no refusal, zero receipt pages), then the Renode
USB bridge socket closed during the additional independent file-read
audit. Shutdown was not clean; that second output was discarded and
does **not** count as another cold pass. The first complete independent
read/export/cold-open receipt above remains the recorded positive run.
An optional `--cold-audit` route instead closes immediately after the
verified writer and performs the independent audit in a fresh stock
guest. The first trial of that route also encountered a closed Renode
USB socket during the preceding write-session scans, before export,
and discarded its SD image. Neither failed retry counts as a cold pass;
the emulator resource/connection failure remains an open investigation.

### Stock file requests without session OPEN

A separate read-only control sent the regular PCM read, native project
read, and project directory request directly to an **idle** stock 7474
guest, with no OPEN or CLOSE command. Each request received zero file
service responses during 3020 ms of guest time. The edited unsaved step
remained on throughout all three windows and the input synthetic SD hash
was unchanged. [No-OPEN control](rhythm-file-no-open-7474.json). Thus
omitting OPEN preserved this live step but did not provide a usable file
read for these requests. This is a bounded observation, not proof that no
other firmware interface exists. Do not bypass the required file-service
session or infer native SAVE success from silence.

### Original PCM identity across protected SAVE and Previous

The isolated [successor writer](../tests/linked/test_protected_prior_pcm_identity.py)
uses the actual original v5 receipt from the first compiled writer. It checks
the deduplicated reference set from the retained native spool and streams
each original PCM file through its stored size/CRC before any protected
copy or native dispatch, then again after the native result. A same-slot,
same-name replacement before dispatch refuses without writes; replacement
after the result permits no new Buddy publication (the protected native
container may already exist). The intact case publishes B and preserves A.
The bounded native spool pages are returned on refusal.

The [cold Previous candidate](../tests/linked/test_protected_previous_pcm_identity.py)
then boots from those actual writer outputs. It checks A's receipt and
referenced audio before offering a recovery target, again after confirmation,
after copying the exact protected native project, and after the explicit
target selection before applying Buddy notes/knobs. An intact A restores
its original notes and settings and releases all leased pages; a same-slot
replacement before recovery writes nothing, and one after selecting the
verified recovery copy refuses Buddy application. The recovered native
copy remains independently available.

Six focused compiled test-hub cases passed. B still uses the earlier v4
candidate in this experimental combination. This is a guard against
silent wrong-audio recovery, **not** historical PCM archival, proof of
all-v5 successive saves, assigned-take recovery, or physical one-gesture
SAVE. The stock guest's native completion and safe file-service lease
remain unproven. A third attempted cold-audit repeat with a bounded
.NET GC heap also encountered a closed Renode socket during writer
preflight; its unclean output was discarded. The first clean stock
handoff remains the only complete actual-guest receipt run.

### Interrupted successor with a protected original

The [protected Previous test](../tests/linked/test_protected_previous_pcm_identity.py)
captures the compiled writer's card before each upload of B's Parts,
Knobs and Title. Each cut starts a fresh host. The current native slot
already contains B. Current must refuse without writing, loading notes
or applying the saved Cutoff.

The earliest cut leaves only A's three Buddy files. Requiring two Parts
rows here would hide the only restorable version. The experimental
reader permits the sole A triplet only for explicit Previous through
the protected native recovery path. It checks the original PCM receipt
and the exact Parts locator. Confirmation copies the verified historical
project to a free pad. The player must select that pad and confirm again
before the older performance can load. B stays on its original pad and
the reader sends no Program Change. Missing protection must refuse
without writing. These synthetic cuts cover completed file boundaries.
They do not model torn sectors, damage to the filesystem or a live
hardware power failure.

### Same-slot reload is not a live-state lease

Two independent complete stock 7474 guest controls use the
[diagnostic runner](../tools/emulation_dashboard/stock_same_slot_reload.py)
on generated synthetic FAT media, never the owner's project. The default
route manually saves pack 2 slot 0 with step 6 lit and level 83. In the
original stand-in, OPEN cleared step 6 and CLOSE left it off. A MIDI
Program Change to the
**same** slot 0 restores step 6 and level 83. The clean exported FAT contains
the saved native step and level (SHA-256
`0beecd25bca01cd9ed723097493f7e8498ee37e625900dc43ec8d980d9509b3a`);
the unrelated native project, sample and input seed remain byte-exact.
[Positive manual SAVE and reload receipt](rhythm-stock-same-slot-reload-7474.json).

The independent `--edit-control` starts with that same saved step and level
preseeded. Without any file-service transaction or native SAVE, a real pad
7 press makes a new unsaved step active. The identical same-slot Program
Change removes that step, leaving the saved step 6 intact. Input image
unchanged. [Later-edit negative control](rhythm-stock-same-slot-edit-7474.json).
Same-slot PC therefore is a destructive project load, not an innocuous echo.
The first longer manual-SAVE trial also observed the same reload and explicit
alternate/return, but stopped at a missing private pad-7 handler; a second
trial lost its executor after the positive observation. A short negative
attempt using pad 6 as a deletion failed to establish the edited state.
None of those incomplete runs counts as a verified result.

```sh
python3 -B tools/emulation_dashboard/stock_same_slot_reload.py \
  --stage "$stage" --renode "$renode" --output "$reload_receipt"
python3 -B tools/emulation_dashboard/stock_same_slot_reload.py \
  --stage "$stage" --renode "$renode" --output "$edit_receipt" --edit-control
```

This rules out blindly reselecting the current project at the end of a
Buddy SAVE. A safe candidate would need an actual native-completion
authority and a proven edit-exclusion lease through the final restore,
or a non-disturbing file route. Exact pack/slot and stopped transport alone
do not establish that no later edit exists. Neither control proves an
automatic completion message, full live-state preservation, or physical
dock behavior. Do not enable an automatic reload on owner media.
