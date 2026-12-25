# Find native songs on the USB Bridge

The USB Bridge page has a read-only **Find native Rhythm project names** panel when
both the FM-1 and Circuit Rhythm are connected. Press Stop on the Rhythm,
open the panel and choose **Scan saved titles**. Search by the native title,
pack name or numeric location. Identically named projects remain separate.
Selecting a result displays the exact pack and project slot and the Projects
page/pad to use on the Rhythm; it does not send Program Change or open the
project, write to the card, change transport or play a sample.

For songs named on the FM-1, select **Include verified Buddy titles (slower)**
before scanning. The optional scan checks for one filename per generation
from 0001 through the latest. It reads only the latest CB Title WAV,
validates its complete silent CBN1 or CBN2 record (including UTF-8
title, record CRC, pack and project), and compares its bound CRC to the
actual saved RUSE v1 file read from that same location. The title appears
only for matching bytes; search matches both the Buddy title and native
name. A malformed, ambiguous or stale record keeps the native name and
says the Buddy title is unverified. No-title projects retain their native
name. The extra scan reads only title WAVs and associated saved native files,
not the actual playable audio; transport failures or files exceeding the
bounded read sizes refuse the optional scan. Uncheck the option for the
faster native directory scan. After a pattern change, [confirm the title
on the FM-1](SONG_BROWSER.md#keep-the-name-after-editing-a-saved-pattern)
and rescan. The bridge never attaches a previous title by slot alone.

The scan is deliberately opt-in. Each directory request uses the existing
serialized Rhythm file service, the observed Stop interval and the exact
connected ports, with strict count, slot and row validation. Cancel, closing
the panel, Start/Continue/Stop, project change and port replacement discard
the displayed snapshot; a valid Buddy Grid playing-kit bit also revokes the
stop interval even without realtime. Idle kit flags, view exit and idle clock do
not grant Stop. A late response cannot populate the replacement
view. A fresh pack directory comparison at the end rejects an observed pack
inventory change. A refused or interrupted scan never publishes a partial
list. Busy archive/restore work refuses the scan. The Buddy title option
also checks the same Stop/port lease on every file reply and re-lists both
the native project and PCM directories after reading the title records.

Native-only rows are directory **title/location hints**. An optional verified
Buddy title means only that the title record matched the observed saved
native bytes by CRC32 during this scan. Neither is a cryptographically
verified song identity, manifest, dependency check or applied project.
The list cannot detect same-name in-place edits or prove a whole song
restores. Use the owner-confirmed Song Manager guide on the powered dock
for that separate route. The FM-1 LCD bridge Open adapter and full native
SAVE acceptance remain separate under #1014/#1016/#1017.

Software proof: `tests/rhythm/bridge-song-inventory.mjs` exercises the real
bridge and directory decoder against synthetic MIDI, and
`BridgeSongSearchTest` in `tests/browser/test_song_simulator.py` drives the
actual USB Bridge page in Chromium. This is not physical-dock evidence.
