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
- **Rhythm Blocked:** verified Arrhythmia `7474` bytes ran through the
  application entry, but the baseline preflight does not check its MIDI
  endpoint. It uses the generic STM32F746 platform, not the separate
  Rhythm-specific boot and flash work.
- **Paired Packs Blocked:** no actual bridge traffic was exercised. A
  genuine Rhythm MIDI reply is a separate milestone; a named catalogue
  test also needs a genuine Rhythm Stop. No mock pad grid or MIDI responses
  can make this check pass.
- **Failed:** wrong inputs, missing current-run evidence or runner error.
  Check the individual device details and available logs.

The terminal preflight exits 2 for the expected blocked state and 1 for a
failed preflight, so scripted runs cannot count either as success.
