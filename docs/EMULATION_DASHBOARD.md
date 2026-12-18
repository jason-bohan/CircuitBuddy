# Local firmware bench

This is a standalone launcher for the actual firmware emulators, not the
playable web preview. It serves only its loopback address and never opens
physical MIDI ports, flashes firmware, or writes to a device's card. The
reference preflight deliberately cannot certify the paired Packs workflow.

## Run on Linux

Use Python 3.10 or newer, the documented
[FM-1 preflight package and runner](FM1_BINARY_EMULATION.md) and Renode 1.17.1.
Provide your own binaries; none are included. For Rhythm, use official stock
5706 with Arrhythmia 0.3.3 applied, then unpack the application file using the
steps in [Rhythm Renode reproduction](RHYTHM_RENODE.md). In the command below,
provide absolute paths. Renode's executable should be alongside its packaged
platforms directory.

```sh
python3 tools/emulation_dashboard/dashboard.py \
  --fm1-live "$FM1_LIVE" --fwsc "$FWSC" \
  --renode "$RENODE" --rhythm "$RHYTHM_BIN" \
  --runs ./build/emulation-dashboard
```

Open http://127.0.0.1:8765/ and select **Run tests**. Use Ctrl+C to stop
the local launcher. You can also use the preflight script directly with
the same four input flags and a new `--out` directory instead of `--runs`.
Run directories are retained under the chosen output folder. The dashboard
only serves the latest run's selected evidence; it does not rehydrate older
runs after restart.

- **FM-1 Passed:** real build `82304C25`, the reference Mixer LCD frame, and
  both device-to-host USB replies after their corresponding queries.
- **Rhythm Recorded proof** with an imported capture means the bench verified the
  supplied application hash and the recorded USB MIDI version exchange for
  build `7474`. Without the capture, the baseline generic STM32F746 smoke
  test still reports **Blocked** after it reaches the application.
- **Paired Packs Blocked:** no actual bridge traffic was exercised. A
  genuine Rhythm MIDI reply is a separate milestone; a named catalogue
  test also needs a genuine Rhythm Stop. No mock pad grid or MIDI responses
  can make this check pass.
- **Failed:** wrong inputs, missing current-run evidence or runner error.
  Check the individual device details and available logs.

The terminal preflight exits 2 for the expected blocked state and 1 for a
failed preflight, so scripted runs cannot count either as success.

### Use the recorded Rhythm version exchange

Add `--rhythm-capture docs/evidence/rhythm-7474/version-capture.json` to the
dashboard or preflight command. Supply the same `--rhythm` application binary.
The capture came from Antigravity's Renode 1.17.1 run with a synthetic flash
volume. It records a read-only request on endpoint 0x01 and the guest reply
on 0x81 ten simulated milliseconds later. You can inspect it independently:

```sh
python3 tools/rhythm-renode/version_proof.py docs/evidence/rhythm-7474/version-capture.json
```

The bench labels this as recorded evidence. Pacdot's paired test needs the
pack listing and the renamed slot on the FM-1 screen as it runs through the bridge.

## Rehearse a connection

This is the **Connection Rehearsal** section of the same Firmware Bench, not
the playable CB Web App and not a live USB connection. Build the local host
simulator once from the repository root, with the pinned submodule present:

```sh
python3 platform/fm1-base/tools/build.py firmware --host
```

Start the launcher above, open **Connection Rehearsal**, and choose **PC
bridge**, **Direct USB**, or **Powered dock**. Choose **Reset** after switching
if you want a fresh walkthrough. Changing modes alone rechecks the current
step. **Next step** advances; **Repeat** rechecks the selected step.

1. Advance from **Looking for Rhythm** to **Rhythm connected**. Check the
   FM-1 LCD, link state, and outgoing MIDI trace in the same view.
2. Read the disposable fixture and tap the first drum row. Look for slot 37
   and the sample waveform on FM-1. These are fixture files, not your pack.
3. Continue through the steps marked **Requires PC bridge** in Direct USB
   or Powered dock. In PC bridge mode these steps say **Bench required**;
   the walkthrough describes them but does not run a live bridge.
4. Step through unplug during the read and reconnect. The script rejects
   the stale file reply and reads the new sample. **Reset** clears the
   walkthrough. It does not reset a real unit or touch the SD card.

**What the labels prove:** **Passed · fixture** means local host code ran
against scripted device responses. The MIDI trace is from that run, not
a capture from a physical Rhythm. **Unavailable** on an executable step
usually means the local host simulator has not been built at
`firmware/build/host/circuitbuddy_host` in the same checkout. This is separate
from the `--fm1-live` runner and the Rhythm capture. Cable, dock power and analog
audio stay **unverified** throughout. Unplug/read recovery does not prove
held-note release or cold attachment on the real pair. The recorded Rhythm
reply is a different check.

For a separate physical pass, use the same backed-up or disposable project
in each topology. Keep FM-1 analog out connected to Rhythm audio in for
sound checks; Rhythm USB does not carry audio.

| Setup | USB host and power | First physical check |
| --- | --- | --- |
| PC bridge | The PC hosts both instruments. Leave the FM-1 in **USB device mode**; do not hold ENV. | Both ports appear in the PC bridge. |
| Direct USB | Power both instruments independently; hold ENV on the FM-1 to switch it to host. The FM-1 supplies no USB bus power. | See whether this cable and Rhythm enumerate. A powered-on Rhythm alone does not prove the link. |
| Powered dock | Same FM-1 host mode, with one externally powered hub/adapter and the Rhythm on a downstream data port. | Repeat the connection and fresh waveform read; report which hub and port were used. |

The rehearsal replays the same host script for executable steps in all three
modes. Its hold-ENV step is **not** a physical PC-bridge instruction.
On hardware, record cold and hot attach separately, then test a read
interruption and a held-note release separately. See [Laptop-free
setup](LAPTOP_FREE.md#direct-drum-waveform-bench) and [Novation’s hardware
guide](https://userguides.novationmusic.com/hc/en-gb/articles/25494352288146-Circuit-Rhythm-hardware-overview).

### Use the live emulator runner

On builds with the runner selector, **Live Emulators (1:1 Renode + FM-1)**
uses the compiled CircuitBuddy host application and a live Rhythm 7474
guest in Renode. This does not emulate the FM-1 chip or a physical cable
or dock. Use the full launcher command above; supplying only
`--renode` will exit without starting the dashboard. The live rehearsal
also expects its own executable at `/tmp/cb-renode-7474/renode` and its
prepared [Rhythm boot stage](RHYTHM_RENODE.md) under
`build/rhythm-renode/midi-verified-4/`, including the firmware, NOR image,
and board model files. The dashboard’s preflight flags do not build or
stage those inputs. If the test says **skipped**, those inputs or the
compiled CircuitBuddy host are missing for that run.

Select **Live Emulators**, then **Reset** and step through the first three
entries. The checked-in [live regression](../tests/test_rehearsal_live_emulators.py)
expects a genuine guest build 7474 identity reply and a genuine file-session
refusal at the first project read. See the response and the stop point in
the trace: **Rhythm connected** is not a named-pack or waveform pass. On
commit `a8a8942`, the dashboard reproduced **Rhythm refused SD read** at
step three. Use
**Fixture** for the later scripted steps. For a headless check from the
same checkout and Python environment:

```sh
PYTHONPATH=tests python3 -m unittest -v tests/test_rehearsal_live_emulators.py
```

## Drive the real FM-1 with Playwright

Install `websocket-client` in the same Python environment
(`python -m pip install 'websocket-client>=1.8,<2'`) to enable the optional
**Start live FM-1** button. It opens a fresh, headless instance of the same
pinned firmware with a local control port and no physical MIDI or saved
flash. Start and stop this instance independently of **Run tests**.

The live controls send actual FM-1 front-panel taps for the 14 buttons and
27 keys (F3 to G5), and clockwise or counterclockwise clicks on all seven
encoders: SEL, Algorithm, K1–K4 and Presets. This is the supported input set
of the pinned emulator remote API. Its MASTER pot and encoder press are
not exposed here. Check the returned LCD pixels, firmware LED state, or digital audio
peak; a button animation is not evidence. The USB responses in the preflight
belong to that separate run, not the live session. Keys here are short
taps; held chords, the Rhythm grid, and paired gestures are not implemented.

The optional Playwright regression uses the production dashboard and
emulator. With Playwright, Chromium, and Pillow installed, run:

```sh
CB_LIVE_FM1="$FM1_LIVE" CB_LIVE_FWSC="$FWSC" \
  python -m unittest discover -s tests -p test_emulation_dashboard.py -v
```

The test presses GLO, checks the actual Mixer LCD and LED, turns K2 down and
back up, then returns Home and checks that each of the 27 keys produces nonzero
digital audio after silence.
A separate native USB run checks the same K2 detent by querying FM-1 Out
before and after (100% → 99%). Neither run checks physical latency or sound.

### Open the native Pack map

With the live FM-1 running, select **Pack map · HOME + EDIT**. The bench
holds HOME, taps EDIT while HOME is still down, and then releases HOME.
These are real guest button events, timed by the emulator. The browser test
checks that EDIT alone shows Sample library, that the combination shows Pack
map, and that EDIT alone still shows Sample library after returning Home.

The unpaired Pack map says **CONNECT THE BRIDGE** and does not show pack
names. This verifies the local FM-1 shortcut and LCD only; **Paired Packs**
remains a separate check requiring genuine Rhythm traffic.

### What each view proves so far

These are checks on the unmodified FM-1 reference build, not a claim that
all inputs have a musical function on every screen. A successful input
request only means the emulator accepted the physical gesture.

| View | Verified using Firmware Bench + Playwright | Not verified in this run |
| --- | --- | --- |
| Wavetable Home | The 27 keys sound from silence. Algorithm and Presets turns reach the emulator but leave this view unchanged. | ALGO engine selection, per-engine PRESETS and other editor mappings. |
| Mixer | GLO opens/closes it; the LED and native LCD agree. K2 −/+ changes/restores the output trim. A separate USB inquiry verifies the one-click 100% → 99% change. | A populated paired mixer or per-track K1 changes. |
| Local ARP | ARP opens the local Wavetable arp, shows its rate as 1/16 and returns Home on a second press. | Native Arrhythmia menu hookup, clock accuracy or paired note routing. |
| Local FX | FX opens the native Juno Chorus insert; HOME returns to Wavetable. | Edits, send behavior or other FX views in this regression. |
| Sample library | Plain EDIT opens Sample library. | Reading or changing samples without a connected endpoint. |
| Pack map | Held HOME + EDIT opens the unpaired native map; later EDIT still works alone. | Named packs, transport Stop and active-slot response from Rhythm. |

Other pages and Rhythm pads/knobs need their own checks. Browser Pattern Lab and
hardware bench results are tracked separately from this table.
