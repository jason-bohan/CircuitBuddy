# Product 2 · Engine-track contract

The rack has eight logical tracks. A page change moves the editor. Each playing phrase keeps its clock position and loop length. Reassigning an extra track keeps its notes, gates, chords and automation, and initializes the newly assigned instrument.

| Track | State and playback owner |
| --- | --- |
| 1 · Drum Kit | The stock project supplies the Rhythm drum assignments and patterns. Its compatibility lane for drum 7 lives in the bridge draft. |
| 2 · WTS | Native track 7 supplies the first melody bar. The bridge keeps the extended phrase. Scan, chorus mode and Tone belong to this project. |
| 3–8 | Each slot can hold a kit, WTS, Resample, Bass, Sampler, Chord, FM, Organ or Formant. Its phrase carries its own bar count. Extra kits remember their eight pack-local sample IDs and use the Rhythm drum lanes. WTS has its own oscillator envelopes, Scan, Tone and chorus line. Bass stores cutoff, resonance, Mono/Poly and arp mode. Each Resample lane triggers its own PCM and can sound alongside the others. |

## Save and recall

Following a stock project reads its kit and leaves its existing steps in place. The bridge draft is keyed by pack and project. The **WTS recording** panel’s **Save full phrase to empty SD sample slot** includes the rack in the existing phrase archive. **Load latest SD phrase** restores it. A rack-only archive leaves the native melody intact. An older WTS archive still restores its native first bar. The Rhythm’s panel Save in Buddy Grid also writes the kit and engine archive to one free sample slot; native Rhythm project edits still need the native Save twice. A fresh session reloads the archive.

A stopped recording or committed region supplies signed, mono, 22,050 Hz PCM to its Resample slot. The bridge saves the exact samples. The native pool has 384 blocks of 128 frames, about 2.23 seconds total across the resident takes including the standalone sampler. A single take can use up to 32,768 frames, about 1.49 seconds. Crops that exceed free capacity leave the previous take playable. Recording stops when its allocated space fills. A newer firmware capability selects per-track routing; the previously installed build retains its shared take.

## Simulator evidence

The native tests render two known PCM clips separately and together while the Bass page is selected. The mixed output matches their sum. A second render checks that changing another WTS track’s Scan leaves the playing track’s PCM identical. Transfer tests exercise out-of-order blocks, duplicate deliveries, capacity refusal and project changes. Bridge tests compare signed PCM after reload, change an occupied slot without losing its phrase, and restore both rack-only and legacy WTS archives.

The FM-1 development package passed the SDK size checks. Its pool uses 320,588 of 344,064 bytes. The Product 2 build SHA-256 was `3344A63256DF1880A668A2ABCC7B12915539D96D282517576D9CD6FDADC01B6C`.

## Bench · owner

1. Follow a spare project with a recognizable existing beat. Assign Resample to tracks 3 and 4. Copy a short kick into 3 and a snare into 4. Two clips under half a second each fit comfortably.
2. Add a hit to each lane, start the loop and open Bass. Listen for both samples. Return to each Resample page and compare the waveforms. Change the step page and check that the selected sound stays put.
3. Assign WTS to another lane. While it plays, turn Scan on a different WTS track. Listen for an unchanged backing tone. Reassign the edited lane to Bass and check its notes, gates and loop length.
4. Stop recording and transport. Save the native test project and the full phrase archive. After a restart, follow the same project and load its latest SD phrase. Compare both takes, patches and sequences, and listen for the original beat. Check for dropouts or stuck notes with the phone connected. Timing, headroom under performance load, analog audio and cold-card recall need this physical check.
