# Building our own Arrhythmia-based Rhythm image (research)

Claude Code cloud session, 2026-12-20. **Research only.** Nothing was flashed, installed, committed or posted, and no SD card or card image was written. The only build attempted was one module (`grid.c`), compiled into a scratch folder.

Upstream references are to [llcoolkm/arrhythmia](https://github.com/llcoolkm/arrhythmia) at `main` = [`829622d`](https://github.com/llcoolkm/arrhythmia/tree/829622d26497b08e6f00737d00cb4ef913d80a11) (2026-12-12). This repo pins [`9f4a5e2`](https://github.com/llcoolkm/arrhythmia/tree/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30). The two commits differ only in `docs/user/install.md` and `web/setup.html` (`git diff --stat 9f4a5e2 829622d`), so every tool and source path below is the same at the pin.

## Answer in one paragraph

Builds 7474 and 7475 are **Arrhythmia build labels**, not Novation build numbers. Both are binary patches applied to Novation's official Circuit Rhythm firmware 2.0.1 (build 5706, bootloader 4799). The patch writes the label into the 16-bit build-info field at image offset `0x1CA`. Nothing is signed or encrypted. The bootloader checks a CRC-32/MPEG-2, the product bytes `01 63` and that the build-info block differs from the installed one.

So the format does not block us. The source does. The public tree contains the ARM sources and the compiler for hook patches. It also has an end-to-end source builder, but only for 0.3.0 (label 7358). The 0.3.3 integration that produced 7474/7475 ("built again from the release line") is published only as a hash-pinned `crpatch/1` JSON, not as a buildable profile. 7474 also fills the 0x70000 application region to within 4 bytes.

Our modules do **not** need a custom image. They are card files that the existing 7474 loads. Only the read-only active-project reply needs firmware, and only for when Buddy Grid is closed: while it runs, Buddy Grid reads the applied slot from stock RAM and sends it to the FM-1 (`AF 67`, #1048, [LINKED_ROUTE_TESTS.md](LINKED_ROUTE_TESTS.md)). The realistic routes are:

- **(A, recommended)** Ask upstream for the 0.3.3 release-line profile, or for a hook slot.
- **(B)** Rebuild from the public 0.3.0 line plus our patch. This is a feature regression from 7474.
- **(C)** Binary-overlay a hook onto 7474. This needs 7474's internal addresses and free flash that is not public.

Validate any of them on the Renode bench before an owner bench step.

## 1. What this repo already has

| Item | Where | Notes |
| --- | --- | --- |
| Pinned Arrhythmia | No submodule or vendored checkout. The only submodule is `platform/fm1-base` (`.gitmodules`). | The pin is by URL and commit in docs: `README.md` (build `grid.c` with `<sdk>/tools/build_module.py`), `docs/ARRHYTHMIA_MODULE_BUNDLE.md` and `ROADMAP.md`. |
| Our Rhythm modules (card files) | `rhythm-companion/grid.c` → `02cbgrid.mod`; `rhythm-companion/afterglow/buddy-play.c` → `07bdplay.mod`; `rhythm-companion/blunt/blunt.c` → `08blunt.mod`; legacy `cbuddy.mod` (host 7228 era) | `drum-engine.c` is the browser kit mixer (`web/drum-engine.wasm`), not Rhythm firmware. |
| Module bundle and card checker | `tools/package_arrhythmia_modules.py`, `docs/ARRHYTHMIA_MODULE_BUNDLE.md` | Packs the 11 stock modules from the pinned commit plus Buddy Grid. It has no firmware. |
| Engine/module SDK checks | `tools/check_engine_pack.py` (calls the SDK `tools/module.py card engine-put --check=7474`) | |
| Renode Rhythm guest | `tools/rhythm-renode/` (`flash_probe.py`, `version_proof.py`, `pack_inventory_proof.py`, `live_usb_bridge.py`, `renode_usb_server.py`, `RhythmSDMMC.cs`, `RhythmNor.cs`, `STM32F7_QuadSPI.cs`), `docs/RHYTHM_RENODE.md` | Boots the raw 458,748-byte `7474.bin` from the owner's local `CR-7474-Renode-handoff`. The handoff is not in git. |
| Firmware Bench and Connection Rehearsal | `tools/emulation_dashboard/` (`dashboard.py`, `rehearsal.py`, `paired_packs.py`, `rhythm_project_load.py`), `docs/EMULATION_DASHBOARD.md` | Pairs the FM-1 host build `circuitbuddy_host` with the live Renode 7474 guest. |
| Bench tests | `tests/bench/test_rehearsal_live_emulators.py`, `test_renode_panel_transport.py`, `test_live_panel_packs.py`, `test_paired_packs.py`, `test_rhythm_module_map.py`, … | The live ones are env-gated (`CB_LIVE_RHYTHM_PANEL`, `CB_LIVE_PANEL_IMAGE`). |
| Path decision | `docs/RHYTHM_FIRMWARE_DECISION.md` | Path B (module on Arrhythmia) is the default. Path C (our own full firmware) is the fallback. |
| Applied-project contract | `docs/RHYTHM_APPLIED_PROJECT.md`, issue #520 | Needs an authoritative applied identity. The fixture uses a session token and a non-wrapping generation. |

**Hard pins to 7474 that a self-built image would trip.**

- `tools/rhythm-renode/pack_inventory_proof.py:19` requires SHA-256 `726cec72…d2fad43`.
- `tools/rhythm-renode/version_proof.py:19` sets `EXPECTED_BUILD = 7474`.
- `flash_probe.py` checks a digest.
- `tools/emulation_dashboard/dashboard.py:108` labels the build as 7474.

To bench another image, these need a parameter, or a second pin set for our image, with the 7474 pins kept as the control.

## 2. How upstream builds and ships 7474/7475

**Input.** The input is Novation's official `.syx` for firmware 2.0.1, build 5706. Its SHA-256 is `11d604a6…0afaf`: 508,861 bytes, decoding to a 370,032-byte image. Users download it from Novation (`components.novationmusic.com/api/v2/firmwares/169/file`). Arrhythmia never ships it. Sources: [README §Install/Requirements](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/README.md) and [`release/v0.3.3.json`](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/release/v0.3.3.json) `input`.

**7474 and 7475.** `release/v0.3.3.json` build `firmware` has output `label: 7474` and image SHA-256 `726cec72…d2fad43`, the same hash this repo pins. The image is 458,748 bytes and the `.syx` is 630,829 bytes. The version query `70` returns `00 3A 32` (RELEASE-NOTES-0.3.3.md §Install). **7475 is a test build "built from the same source as 7474"**, used for unit tests. It is not in the public release JSON, and its exact difference from 7474 is not published (RELEASE-NOTES-0.3.3.md lines ~184–200; unverified beyond that). The tag `v0.3.3` is at `c822ce3b`.

**Format and packaging.**

- [`tools/syx.py`](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/tools/syx.py) shows the Novation update format:
  - `F0 00 20 29 00 71` INIT (device `0x63` = Rhythm), then `7C` HEADER (size and CRC-32/MPEG-2), then `72` WRITE blocks of 32 bytes as 37 7-bit bytes.
  - The final `73` carries the vector table, so an interrupted update never boots.
- [`tools/crpatch.py`](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/tools/crpatch.py) defines `crpatch/1`. A release JSON holds only Arrhythmia bytes. Stock spans are referenced by `expect_sha256` or `copy` pieces of the user's own stock file. Input and output are fully pinned. `scan` rejects any 16-byte window of published bytes found in stock.
- "Installer-compatible" therefore means a `crpatch/1` JSON. The [installer](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/web/index.html) embeds 0.3.3 and has a *"Developer: load another release JSON"* file input (line ~80).
- The installer refuses bootloaders other than 4799 and running builds other than 5706 or labels 6000–9999. It also refuses a label equal to the running one (lines ~596–603).

**Signing and bootloader.** No signature or encryption. Per [`docs/dev/flashing.md` §What the bootloader installs](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/docs/dev/flashing.md), bootloader 4799 accepts an image when:

- it is at most 0x70000 bytes;
- the HEADER has type 0 and a CRC ≠ `FFFFFFFF` that matches the image;
- the product bytes at `0x1CC` are `01 63`;
- **the build-info block at `0x1C8` differs from the installed one.** There is no version ordering.

The update protocol never writes the bootloader ([`backup-and-recovery.md`](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/docs/dev/backup-and-recovery.md)). Arrhythmia answers the Universal Device Inquiry as 5706, so Novation Components cannot be used to return to stock. Use the installer's *Back to stock* or `tools/flash.py`.

**Build toolchain.** clang targeting `thumbv7em-none-eabi -mcpu=cortex-m7 -Os -ffreestanding`, plus `llvm-readelf-21` and `llvm-objcopy-21`. That means LLVM 21, inferred from the tool names. No version doc was found. It is **not** `arm-none-eabi-gcc`.

- [`tools/build_lightshow.py`](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/tools/build_lightshow.py) lines 791–853 compile `patches/src/*.c` into relocation-free code. That code is placed after the stock image (`CODE_AT 0x0806A570`) and reached by rewriting BL call sites. The `SITES` table includes `hook_apply_load 0x08037EB2`, `hook_apply_clear 0x080386A8` and `hook_apply_pack 0x08038750` (lines 31–41).
- The DSP parts use a pinned DSP56300 line assembler built from source (`tools/dspvoice/toolchain/`). CI ([`.github/workflows/tests.yml`](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/.github/workflows/tests.yml)) runs unit and web tests only, by manual dispatch. **No CI builds firmware.**

**What is reproducible from public source** ([`docs/README.md` §Rebuilding the images](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/docs/README.md)):

| Release | Public route | From source? |
| --- | --- | --- |
| 0.3.1 / 0.3.2 / 0.3.3 (7388 / 7400 / 7474) | `crpatch.py apply release/v0.3.x.json <stock.syx> out.syx --build firmware` | **No.** It applies a pinned binary patch only. |
| 0.3.0 (7358) | `tools/rel030_release.py --stock … --fm fm.dse --out DIR`, with profile `arrhythmia-firmware-arm-engopt` and byte pins | Yes, but the pins are bound by `tools/rel030release/source-manifest.json`. **20 of its 33 pinned files have since changed at HEAD**, including `trackmodes.c`, `devkit_abi3.c` and `build_lightshow.py` (checked locally by hashing). So a HEAD rebuild of 7358 will fail its pins by design. |
| 0.2.x (7323/7329/7339), devkit 7228 | `build_lightshow.py` profiles plus the `dspvoice*` builders | Yes (documented). |

Every public `OR_PROFILES` entry in `build_lightshow.py` carries label 7304 or older and is marked "ARM-only base … emulation only, never flashed". **There is no public profile, label or builder for 7474.** [`tools/export_public.py`](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/tools/export_public.py) states that the public repo is a curated export of a private one. The "release line" that rebuilt 7474/7475 byte-for-byte is therefore not public. Whether HEAD `patches/src/` compiled under some profile equals 7474's ARM part is **unverified**.

**Flash budget.** The 7474 image is 458,748 bytes against the bootloader cap 0x70000 = 458,752. That leaves 4 bytes, unless part of the image is erased-flash fill. That is unverified without decoding the image.

**Modules (.mod) and engines (.dse).**

- Modules are card files, not part of the image. They load at runtime through the picker (Shift + Sample Rec) or SysEx `60 04/05`, and are written to the card with `60 10` (cardwrite).
- [`tools/build_module.py`](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/tools/build_module.py) compiles `.text`-only code with no relocations into ITCM at `0x400`. It prepends a `CRM1`/`CRM2` header with a CRC-32. Max size is `0x3C00`. A `CRX1` capability trailer is added for pattern write (host ABI 4).
- Engines are `.dse` (CRE3) DSP files checked by `tools/engine_file.py` and `cre3_check.py`.
- A firmware image can hold one *built-in* module (host-table word 3, e.g. `modules/paint.c`). Release profiles set `builtin=0` ("card only").
- SysEx reference: [`docs/dev/devkit-sysex.md`](https://github.com/llcoolkm/arrhythmia/blob/829622d26497b08e6f00737d00cb4ef913d80a11/docs/dev/devkit-sysex.md). `0C 00` returns `why`, a 3×7 `gen`, `writes` and `site` (0 attach, 1 load or absent slot, 2 clear, 3 pack switch). It returns no pack, slot or boot identity, which matches #520.

**Local check (toolchain sensitivity).** Building `rhythm-companion/grid.c` with the pinned `9f4a5e2` `build_module.py` on Ubuntu clang 18.1.3 failed: `module too big for its request block: block 0x39b0..0x3ee0 past 0x3e00`. The committed `02cbgrid.mod` (13,244 bytes, SHA-256 `ef5289d4…7fb70`) was built with a different clang. **A self-build must pin LLVM 21** (or whatever the SDK expects) and compare bytes.

## 3. Integration point for the read-only active-project reply

In [`patches/src/trackmodes.c` L155–214 @9f4a5e2](https://github.com/llcoolkm/arrhythmia/blob/9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30/patches/src/trackmodes.c#L155-L214), `TM_HOOK` wraps the three stock apply calls. Each wrapper calls the original apply first and then `tm_apply(P, site)`, which records `t->P`, `t->store`, `t->why`, `t->site` and `t->gen++`. That is the right place to publish a snapshot:

- boot nonce;
- apply generation;
- site;
- pack and slot of `P`;
- saved or blank state.

It would be published through a **new** versioned SysEx sub-command. That command must:

- answer without a running module;
- never call any project, save or transport function;
- keep `0C` unchanged.

**Open:** how to derive pack and slot from `P` and the stock state. No public symbol map exists. That is the purpose of Pacdot's planned `task/pacdot-rhythm-apply-log` logger (#520). That branch was **not found** on `origin` (`git ls-remote`, 2026-12-20).

## 4. Feasibility, blockers and risks

- **Novation firmware.** It is not ours to redistribute. Arrhythmia's MIT licence excludes it (README §Licence). The exact Novation EULA terms were not checked (unverified).
  - Follow upstream policy. Decoded or patched `.bin`/`.syx` files and stock-derived intermediates stay local and are never committed (docs/README.md §Rebuild 0.3.0). Publish only a `crpatch/1` JSON that passes `crpatch.py scan`.
  - This repo's `docs/RHYTHM_FIRMWARE_DECISION.md` already forbids copying or disassembling Novation code into the repo.
- **Signing keys.** None are needed (§2).
- **Missing release-line source for 7474.** This is the main blocker. Route C (overlaying 7474) needs 7474's addresses for `tm()`, the SysEx dispatcher and free flash. Those can only be found by analysing the patched image locally, and the flash is nearly full.
- **Bricking and recovery.**
  - The bootloader is not overwritten, and a failed CRC installs nothing.
  - A non-booting image was never observed upstream. Bootloader mode (Sample Rec + Sample + Note at power-on) with `flash.py` is documented as an **untested** rescue. The debug port is also untested (backup-and-recovery.md §When a flash goes wrong).
  - Hence: test only on a spare unit first, if one exists.
- **Labels.** Pick a label in 6000–9999 that differs from 5706, 7474, 7475 and any future upstream label. Record it in ROADMAP. There is a collision risk with future upstream labels, so coordinate.
- **Licence of our additions.** Arrhythmia is MIT (`rhythm-companion/ARRHYTHMIA-LICENSE.txt`). The Rings and 303 engines include MIT ports. The 0.3.3 notes also mention MPL-2.0 in the module bundle (`docs/ARRHYTHMIA_MODULE_BUNDLE.md`). Keep notices.

## 5. Recipe (local; nothing flashed)

**Prerequisites:** Linux, Python 3.12, clang and LLVM 21 (`llvm-readelf-21`, `llvm-objcopy-21`), Renode 1.17.1, and the owner's official `circuit-rhythm-5706.syx`, kept locally and never committed.

1. **Modules only (no firmware needed).** Do this today.

   ```sh
   git clone https://github.com/llcoolkm/arrhythmia && git -C arrhythmia checkout 9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30
   C_INCLUDE_PATH=arrhythmia/modules python3 -I arrhythmia/tools/build_module.py rhythm-companion/grid.c /tmp/02cbgrid.mod
   cmp /tmp/02cbgrid.mod rhythm-companion/02cbgrid.mod     # must match; otherwise the toolchain differs
   python tools/package_arrhythmia_modules.py --arrhythmia arrhythmia --output CircuitBuddy-Arrhythmia-Modules.zip
   ```

   Repeat for `afterglow/buddy-play.c` and `blunt/blunt.c`.

2. **Reproduce the 7474 baseline offline.**

   ```sh
   python3 -I arrhythmia/tools/crpatch.py apply arrhythmia/release/v0.3.3.json circuit-rhythm-5706.syx build/7474.syx --build firmware
   python3 -I arrhythmia/tools/syx.py unpack build/7474.syx build/7474.bin
   ```

   `sha256sum build/7474.bin` must be `726cec72…d2fad43`, the same image the Renode bench boots.

3. **Pick a route for the status patch.**
   - **A (preferred):** ask the maintainer to publish the 0.3.3 release-line profile, or to reserve a read-only status hook. Then build with `build_lightshow.py` and that profile, setting our label. This keeps every 7474 feature.
   - **B:** start from `rel030_release.py` and its pinned 0.3.0 sources (checkout of the commit whose sources match `source-manifest.json`). Add the snapshot command in `trackmodes.c` and the SysEx dispatch, change `LABEL`, then regenerate the manifest and pins. The cost is losing the 0.3.1–0.3.3 features (303 engine, engine format minor 2, step tools). Check that Buddy Grid's host ABI 4 (pattern write) is present in that profile: the `engopt` profile has `pwrite=1`.
   - **C:** overlay 7474 with a crpatch spec. Do this only if free flash and addresses are established locally. It is the highest risk.

4. **Package.**

   ```sh
   python3 -I arrhythmia/tools/crpatch.py build SPEC.json circuit-rhythm-5706.syx release/circuitbuddy-<label>.json --name ...
   ```

   Then `crpatch.py scan` must pass, and `crpatch.py apply` must reproduce the pinned output twice. That JSON is the installer-compatible artifact.

5. **Renode bench, before any hardware.**
   - Parameterise `flash_probe.py`, `version_proof.py` and `pack_inventory_proof.py` so they accept our image SHA and label alongside the 7474 control.
   - Run the boot and flash checks from `docs/RHYTHM_RENODE.md`.
   - Run the version proof: expect our label in `70`.
   - Run `tests/bench/test_rehearsal_live_emulators.py` and the paired Packs tests against our image.
   - Add fixtures for the new reply: unchanged A across a guest reconnect; A→B; queued-but-not-applied B; stale reply; reboot with a repeated generation; a saved stock project without the extension; a genuinely empty project; an unsupported build (7474) that stays on manual selection.
   - Assert that the reply causes no NOR or SD write. Hash the card image before and after.
   - Assert that it sends no transport or Program Change.
   - Renode runs the ARM code, so the apply hooks execute there. Real DSP and audio are not proven by it.

6. **Owner bench (steps for the owner; never performed by agents).**
   1. Back up the microSD card with a reader and the NOR with `tools/norbackup.py usb auto`.
   2. Use a spare unit if available. Check `70` shows bootloader 4799.
   3. Load our release JSON in the installer's *Developer: load another release JSON*, with the official 5706 file.
   4. Confirm with Play. Expect `73 7F`, about 10 s off USB, then `70` showing our label.
   5. Run the #520 reconnect matrix.
   6. If anything fails, use *Back to stock* (5706), then reinstall 7474.

## Unverified items

- What distinguishes 7475 from 7474.
- The LLVM version upstream uses.
- How much of 7474's last 4 bytes, or its fill, is actually free.
- Whether HEAD sources plus some profile reproduce 7474's ARM part.
- Novation EULA terms.
- That bootloader-mode recovery works.
- Pacdot's `task/pacdot-rhythm-apply-log` branch: not found on origin.
