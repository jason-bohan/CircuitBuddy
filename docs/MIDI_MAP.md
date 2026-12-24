# CircuitBuddy Complete MIDI & SysEx Map

Source-verified MIDI and SysEx specification for **CircuitBuddy FM-1** (`firmware/app.c` and included headers), **Circuit Rhythm / Buddy Grid `02cbgrid.mod`** (`rhythm-companion/grid.c`), and the **Web MIDI Bridge** (`web/fm1-bridge.js`, `web/engine-slots.js`, `web/rhythm-kit.js`, `web/split-keyboard.js`, `web/rhythm-sample.js`, and companion modules).

---

## 1. Transport & Channel / Device Addressing

### Device Ports & Transports
- **CircuitBuddy FM-1** (`web/fm1-bridge.js:79`, `web/scan-midi.js:1`):
  - **USB MIDI**: Matched by port name `/CircuitBuddy FM-1/i`. Carries all channel MIDI, realtime transport, and `F0 7D 43 42` / `F0 7D 4C 43` SysEx.
  - **USB Host Mode (Direct Rhythm)**: FM-1 can act as USB Host to Circuit Rhythm (`firmware/app.c:1083-1084`, `firmware/direct-rhythm.h`), speaking Novation file/settings SysEx and native Rhythm MIDI directly.
  - **BLE Display Stream**: `F0 7D 46 53 <op> F7` (`240, 125, 70, 83`, `'F','S'`) subscribes to the 240px Big Screen row stream over `TO_BLE_HOST` (`0x00`/`0x01`/`0x02`) or `TO_USB` (`0x02`) (`firmware/app.c:284`, `firmware/phone-display.h:9-31`).
- **Circuit Rhythm / Buddy Grid (`02cbgrid.mod`)** (`web/scan-midi.js:2`, `rhythm-companion/grid.c:133-144`):
  - **USB MIDI**: Matched by port name `/Circuit[\s_-]*Rhythm/i` (`web/rhythm-sample.js:11`, `web/scan-midi.js:2`).
  - **Host Build 7474 (`MC_ABI >= 4`)**: `02cbgrid.mod` sends/receives MIDI through the Arrhythmia host word `host(7, msg, 0, 0)` (`rhythm-companion/grid.c:136-144`).

### SysEx Headers
| Header (Hex) | Header (Dec) | Scope | Source |
| --- | --- | --- | --- |
| `F0 7D 43 42 <cmd> ... F7` | `240 125 67 66 <cmd> ... 247` | CircuitBuddy (`'C','B'`) Bridge <-> FM-1 protocol | `firmware/app.c:285`, `web/fm1-bridge.js:19` |
| `F0 7D 4C 43 <op> ... F7` | `240 125 76 67 <op> ... 247` | FM-1 Remote (`'L','C'`) button pulse (e.g. `1 64 0` = HOME) | `web/rhythm-kit.js:387-388` |
| `F0 7D 46 53 <op> F7` | `240 125 70 83 <op> 247` | FM-1 Big Screen (`'F','S'`) display subscribe | `firmware/app.c:284`, `firmware/phone-display.h:13-29` |
| `F0 00 20 29 01 63 ... F7` | `240 0 32 41 1 99 ... 247` | Novation Circuit Rhythm SysEx (`03` = file protocol, `49`/`09` = settings) | `web/rhythm-sample.js:3`, `web/rhythm-kit.js:76,96` |
| `F0 00 20 29 00 60 10 0B F7` | `240 0 32 41 0 96 16 11 247` | Arrhythmia card `engstatus` query (Formant detection) | `web/formant-live.js:4,55` |

### MIDI Channel Map (1-indexed channel / 0-indexed nibble)
| Channel (1-idx) | Nibble | Owner / Usage | Source |
| --- | --- | --- | --- |
| Ch 1–8 (or mapped) | `0..7` | Native Circuit Rhythm tracks 1–8 (per-pack `channels[0..7]` from Novation settings) | `web/rhythm-kit.js:93,209` |
| Ch 3–8 | `2..7` | Bridge -> FM-1 assigned WTS (`type 2`) & Resample (`type 3`) notes + Scan poly pressure | `firmware/app.c:930-947`, `web/engine-slots.js:131` |
| Ch 9–13, 16 | `8..12, 15` | Bridge -> FM-1 assigned Bass (`4`), Chord (`5`), FM (`6`), Organ (`7`) notes (`slots[2..7]`) | `firmware/app.c:910-919`, `web/engine-slots.js:16,131` |
| Ch 14 | `13` (`0xAD`/`0x9D`) | Buddy Grid -> FM-1 Jacquard roll snapshot (`0xAD`); Legacy Resample fallback / take trigger (`0x9D`) | `rhythm-companion/grid.c:409-410`, `firmware/app.c:927-928`, `web/engine-slots.js:131` |
| Ch 15 | `14` (`0x9E`/`0x8E`/`0xBE`) | Primary WTS / selected synth lane Note On/Off (`0x9E`/`0x8E`) & FM-1 physical CCs (`0xBE`) | `rhythm-companion/grid.c:148,212`, `firmware/app.c:920,948`, `web/engine-slots.js:628` |
| Ch 16 | `15` (`0xAF`/`0xCF`) | Buddy Grid control/status CCs (`0xAF`) & Rhythm project Program Change (`0xCF`) | `rhythm-companion/grid.c:178`, `web/rhythm-kit.js:352` |

---

## 2. Circuit Rhythm (`02cbgrid.mod`) -> Bridge / FM-1 MIDI Map

All messages emitted by `rhythm-companion/grid.c` via `midi(msg)` (`host(7, msg, 0, 0)`).

### 2.1 Channel 16 Control Change (`0xAF` / `175`) — Control Surface & State

| CC (Hex) | CC (Dec) | Data2 / Payload | Meaning & Trigger | Source |
| --- | --- | --- | --- | --- |
| `0x30..0x37` | `48..55` | `64 + delta` (`1..127`) | Held **Mixer** + encoder `0..7` turn -> slot pan in Bridge Mixer (`slot = CC - 48`) | `grid.c:751-752`, `fm1-bridge.js:416-422` |
| `0x38..0x42` | `56..66` | `0..31` / `0..3` / `0..8` / `0..1` | Kit layout dump (`layout_messages()`), at start-up and on every layout change: `56..63`=pad pos `0..7`, `64`=shape, `65`=edit (`0` or sound `+1`), `66`=save. Kept apart from the `80..87` knob turns; `jacquard-live.js` sends it to the FM-1 as SysEx `63` and saves it on `66 = 1` | `grid.c:185-195`, `jacquard-live.js:325-337` |
| `0x43` | `67` | `slot + 64 × (loads & 1)` (`0..127`) | **Applied project** (#520, #1048): the slot the Rhythm has loaded (0-based, as its Program Change) and the parity of Arrhythmia's load count, so a same-slot reload changes the value. Read from host 7474's stock project controller and track-modes block (`applied_project()`); sent every 32 frames (~340 ms) once two samples agree, never during a load and never for a queued request; silent when anything doesn't check out | `grid.c` `applied_project()`, `firmware/direct-rhythm.h` |
| `0x4B` | `75` | `1` (`0x014BAF`) | **Save** / exit gesture (`index == 25`, `pattern_host()`) -> triggers Buddy archive save | `grid.c:512`, `fm1-bridge.js:372-382` |
| `0x50..0x57` | `80..87` | `64 + delta` (`1..127`) | Plain encoder `0..7` turn (Mixer open, or no held pad; `knob = CC - 80`) | `grid.c:751-752`, `fm1-bridge.js:423-430` |
| `0x5C` | `92` | `slot` (`1..7`) | Hold **Mixer** + tap **Note** on slot >= 1 -> toggle ARP/Bass overlay on FM-1 | `grid.c:691`, `engine-slots.js:634-644` |
| `0x5D` | `93` | `0..7` (Sample) / `8..15` (Note) | Number button `1..8` tap (`index + 8 * page_key`) when no pads held | `grid.c:761`, `fm1-bridge.js:386-399` |
| `0x5E` | `94` | `(slot * 8) + ink` (`0..63`) | Slot colour (`slot 0..7`, `ink 0..7`), cycled on Mixer+slot or refreshed 1/frame | `grid.c:459-461,699`, `fm1-bridge.js:411-415` |
| `0x5F` | `95` | `1` (`0x015FAF`) | Plain **Mixer** button tap (on release) -> toggle FM-1 Buddy Mixer | `grid.c:682`, `fm1-bridge.js:408-410` |
| `0x60` | `96` | `64 + delta` (`1..127`) | **Tune** (`knob 0`) turn on assigned synth (`slot >= 2`) in Sample view | `grid.c:747,751`, `fm1-bridge.js:424` |
| `0x6C` | `108` | `(slot * 4) + action` | Held engine button `2..8` (`slot 1..7`): `action 0`=down, `1`=up, `2`=confirm, `3`=open picker. On the hub (FM-1 hosting, no bridge) the FM-1 answers it for slots `2..7` (`firmware/hub-engines.h`) | `grid.c:484,718,728`, `engine-slots.js:673-691` |
| `0x6D` | `109` | `1`, `3`, `4`, `5` | Assigned slot `3..8` transport/mode: `1`=REC tap, `3`=REC+PLAY, `4`=overdub, `5`=replace | `grid.c:709,827`, `engine-slots.js:769` |
| `0x6E` | `110` | `1` or `2` | Native Rhythm kit bar count (`1` or `2` bars) | `grid.c:477`, `engine-slots.js:671` |
| `0x6F` | `111` | `64 + delta` (`1..127`) | **Start** (`knob 1`) turn in Sample view (or with held kit pad) | `grid.c:749,751`, `engine-slots.js:645-709` |
| `0x70` | `112` | `0` or `16 + capture + (play<<3)` | Kit state in Sample kit view (`engine_slot < 2`) | `grid.c:507-508` |
| `0x71` | `113` | `0..1` (`kit_mask >> 7`) | Kit held-pad bitmask bit 7 (pad 8) | `grid.c:497`, `rhythm-kit.js:370-373` |
| `0x72` | `114` | `0..127` (`kit_mask & 127`) | Kit held-pad bitmask bits 0..6 (pads 1..7) | `grid.c:497`, `rhythm-kit.js:370-373` |
| `0x73` | `115` | `1` (overdub) / `2` (replace) | Drum replace mode (`REC + 7/8` or `7/8` in kit Sample view) | `grid.c:711,883` |
| `0x74` | `116` | `1..8` (`t + 1`) | Kit pad strike notice (displays pad `1..8` on FM-1 Kit page) | `grid.c:498,1019`, `rhythm-kit.js:375` |
| `0x76` | `118` | `1..5`, `7` | Record notice: `1`=arm, `2`=stop/disarm, `3`=wait (`REC+PLAY`), `4`=synth overdub, `5`=synth replace, `7`=pending kit hit (`0x0776AF`) | `grid.c:499,710,898,1021` |
| `0x77` | `119` | `1..15` | Row/slot focus: `1..8`=drum track, `9`=FM-1 WTS, `10..15`=assigned slots `3..8` (bridge maps `CC 93` Note `8..15` here). On the hub the FM-1 opens that slot's engine page or **Choose engine**, and `9` opens WTS (`firmware/hub-engines.h`) | `grid.c:403,769,938`, `fm1-bridge.js:397-407` |
| `0x78` | `120` | `0..2` | **Patterns** hold + pad `1`/`2`: `1`=cue Verse, `2`=cue Fill, `0`=cancel | `grid.c:675`, `engine-slots.js:664-670` |

### 2.2 Polyphonic Aftertouch (`0xAD`, Ch 14) — Jacquard Roll Display Snapshot

Emitted by `publish_roll()` (`grid.c:409-447`) and routed by `fm1-bridge.js:438` -> `app.c:757-785, 928`:

| Key (Dec) | Key (Hex) | Value | Meaning | Source |
| --- | --- | --- | --- | --- |
| `0..31` | `0x00..0x1F` | `pitch` (`2*s`) / `gate` (`2*s+1`) | 16-step clip data (`0` if step empty; pitch `29..103`, gate `1..96`) | `grid.c:442-443` |
| `100` | `0x64` | `1` | Snapshot start marker | `grid.c:440` |
| `101` | `0x65` | `1` | Snapshot end marker (commits `cb_roll_pending`) | `grid.c:441` |
| `102` | `0x66` | `0..15` or `127` | Playhead cursor step (`127` = stopped) | `grid.c:428-429` |
| `103` | `0x67` | `0` | Exit roll view | `grid.c:415,814` |
| `104` | `0x68` | `29..100` | Roll base pitch | `grid.c:426,770,815,818` |
| `105` | `0x69` | `0..1` | Roll page (`0`=steps 1–8, `1`=steps 9–16) | `grid.c:426` |
| `106` | `0x6A` | `0..15` or `127` | Currently held/selected step (`127` = none) | `grid.c:437` |
| `107` | `0x6B` | `0..1` | `!follow` (`0`=follow playhead, `1`=pinned) | `grid.c:423,770,815,821,823` |

### 2.3 Polyphonic Aftertouch (`0xAC..0xA2`, Ch 13..3) — Step Edit & Keyboard

| Status | Ch (1-idx) | Data1 | Data2 | Meaning | Source |
| --- | --- | --- | --- | --- | --- |
| `0xA2` (`162`) | 3 | `step` (`0..31`) | `64 + delta` (`1..127`) | Legacy drum 7 relative velocity edit | `grid.c:184`, `engine-slots.js:756-759` |
| `0xA3` (`163`) | 4 | `step` (`0..31`) | `0` or `velocity` (`1..127`) | Legacy drum 7 hit (`>0`) or clear (`0`) | `grid.c:185`, `engine-slots.js:760-767` |
| `0xA4` (`164`) | 5 | `pad` (`0..7` or `32..95`) | `velocity` (`0..127`) | *(Bridge/Sim input)* Kit finger pads `0..7` or grid step toggle `32..95` | `engine-slots.js:650,807-826` |
| `0xA5` (`165`) | 6 | `24..48` or `127` | `vel` (`0..127`) / `63`,`65` | Split keyboard note (`24+k`, `k=0..24`), or `key=127` octave (`63`=down, `65`=up) | `grid.c:785,808`, `split-keyboard.js:40-72`; in Buddy Play `08blunt.mod` sends the same words straight to the docked FM-1 (`firmware/direct-rhythm.h`, `buddy-play-direct.h`) |
| `0xA6` (`166`) | 7 | `pitch` (`29..103`) | `64 + delta` (`1..127`) | Held step relative pitch edit (Knob 1 / Tune) | `grid.c:833,916,926`, `engine-slots.js:789` |
| `0xA7` (`167`) | 8 | `pitch` (`29..103`) | `64 + delta` (`1..127`) | Held step relative velocity edit (Knob 2 / Start) | `grid.c:833,916,926`, `engine-slots.js:788` |
| `0xA8` (`168`) | 9 | `pitch` (`29..103`) | `64 + delta` (`1..127`) | Held step relative gate edit (Knob 3/4 / Length, Slope) | `grid.c:833,916,926`, `engine-slots.js:787` |
| `0xA9` (`169`) | 10 | `pitch` (`29..103`) | `gate` (`6..96`) | Held step absolute gate tie `(end - start + 1) * 6` | `grid.c:845,969`, `engine-slots.js:786` |
| `0xAA` (`170`) | 11 | `pitch` (`29..103`) | `step + 1` (`1..16`) | Select/focus held step (`1`-indexed) | `grid.c:832,844,853,974`, `engine-slots.js:780` |
| `0xAB` (`171`) | 12 | `pitch` (`29..103`) | `step + 1` (`1..16`) | Tap step toggle on/off | `grid.c:854,995`, `engine-slots.js:782` |
| `0xAC` (`172`) | 13 | `pitch` (`29..103`) | `step + 1` (`1..16`) | Release held step | `grid.c:855,1001`, `engine-slots.js:781` |

### 2.4 Channel Notes, Program Change & Realtime

| Status | Meaning | Source |
| --- | --- | --- |
| `0x9E <pitch> <vel>` / `0x8E <pitch> 0` | Ch 15 Note On/Off for primary Jacquard/WTS clip playback | `grid.c:148,212` |
| `0xCF <program>` (`207`) | Ch 16 Program Change from Rhythm host: `0..63` immediate project load, `64..127` queued | `rhythm-kit.js:352-366`, `engine-slots.js:710` |
| `0xF8` / `0xFA` / `0xFB` / `0xFC` | Realtime Clock (`248`), Start (`250`), Continue (`251`), Stop (`252`) | `engine-slots.js:711-734`, `rhythm-kit.js:376-377` |

---

## 3. FM-1 (`firmware/app.c`) <-> Bridge MIDI & SysEx Map

### 3.1 CircuitBuddy SysEx (`F0 7D 43 42 <cmd> ... F7`)

All commands use header `F0 7D 43 42` (`240, 125, 67, 66`).

| Cmd (Dec) | Cmd (Hex) | Dir | Payload (after `F0 7D 43 42 <cmd>`) | Meaning | Source |
| --- | --- | --- | --- | --- | --- |
| `5` | `0x05` | B -> F | `1, 1, 1, 1, 1, 1, 1` | Bridge hello & capability flags (`v1, editor, pages, zoom, kit_peaks, focus_reports`) | `app.c:536-542`, `fm1-bridge.js:485` |
| `16` | `0x10` | F -> B | `tokLo, tokHi, kind, pack, slot, [1\|2, page] \| [1, in, out]` | Request pack/file list (`kind 0..1`), sample load/preview/region/editor (`kind 2..6`) | `app.c:146-156`, `fm1-bridge.js:364-368` |
| `17` | `0x11` | F -> B | `tokLo, tokHi, seqLo, seqHi` | Acknowledge packet `seq` for request `token` | `app.c:652-653`, `fm1-bridge.js:363` |
| `18` | `0x12` | B -> F | `tokLo, tokHi` | Transfer heartbeat (resets FM-1 8 s timeout) | `app.c:579`, `fm1-bridge.js:256` |
| `32` | `0x20` | B -> F | `tokLo, tokHi, seqLo, seqHi, id, <ascii...>` | Directory entry (`id` + printable ASCII name) | `app.c:594-604`, `fm1-bridge.js:46` |
| `33` | `0x21` | B -> F | `tokLo, tokHi, seqLo, seqHi, frames(3×7b), rate(3×7b), peaks[200]` | Sample header + 100-column min/max overview (`0..127`) | `app.c:605-609`, `fm1-bridge.js:62` |
| `34` | `0x22` | B -> F | `tokLo, tokHi, seqLo, seqHi, pcm(3×7b per sample)...` | 16-bit PCM sample chunk (3 × 7-bit bytes per sample) | `app.c:610-611`, `fm1-bridge.js:75` |
| `35` | `0x23` | B -> F | `tokLo, tokHi, seqLo, seqHi` | End of directory or sample transfer | `app.c:612-647`, `fm1-bridge.js:47,266` |
| `36` | `0x24` | B -> F | `tokLo, tokHi, seqLo, seqHi, <ascii...>` | Transfer error message | `app.c:648`, `fm1-bridge.js:274` |
| `37` | `0x25` | B -> F | `tokLo, tokHi, seqLo, seqHi, totalLo, totalHi, page` | Paged directory header (`total` entries, `page` index) | `app.c:587-593`, `fm1-bridge.js:44` |
| `48` | `0x30` | F -> B | `revLo, revHi, count(3×7b), pack` | Offer stopped local Resample take for SD save | `app.c:162`, `fm1-bridge.js:331-362` |
| `49` | `0x31` | B -> F | `revLo, revHi, blockLo, blockHi` | Request 160-sample block of local take | `app.c:543`, `take-save.js:58` |
| `50` | `0x32` | F -> B | `revLo, revHi, blockLo, blockHi, pcm(3×7b)...` | Reply with up to 160 PCM samples of local take | `app.c:170-175`, `take-save.js:43-53` |
| `51` | `0x33` | B -> F | `revLo, revHi, <ascii...>` | Take save status message | `app.c:553`, `fm1-bridge.js:357` |
| `52` | `0x34` | B -> F | `ch, slot, start, len, nameLen, <name...>, peaks[200], pack` | Show Rhythm drum track + 200-byte overview | `app.c:557-575`, `rhythm-kit.js:305` |
| `53` | `0x35` | B -> F | `ch, slot, start, len` | Update drum track start/length markers | `app.c:576-578`, `rhythm-kit.js:251` |
| `54` | `0x36` | F -> B | `ch, slot, start, len` | Edit Rhythm drum track start/length | `app.c:1255`, `rhythm-kit.js:423-430` |
| `55` | `0x37` | F <-> B | `ch, slot, newSlot` (F->B) / `pack` or `127` (B->F) | F->B: Audition replacement; B->F: Set/retire FM-1 kit pack (`127`=retire) | `app.c:531,1172`, `rhythm-kit.js:111,142,441` |
| `56` | `0x38` | F <-> B | `ch, slot, newSlot` (F->B) / `pack, slot, frames(3×7b)` (B->F) | F->B: Replace drum slot; B->F: Allocate FM-1 kit PCM slot | `app.c:532,1157`, `rhythm-kit.js:163,431` |
| `57` | `0x39` | B -> F | `state, mode, bar(3×7b), step, carryP, carryG, 1, pairs[32]` | Live piano-roll bar snapshot (`1..4` state, `0/1` overdub/replace) | `app.c:535,693-703`, `engine-slots.js:477` |
| `58` | `0x3A` | B -> F | `pack, slot, pcm(3×7b)...` | Append PCM chunk to FM-1 kit slot | `app.c:533`, `rhythm-kit.js:168` |
| `59` | `0x3B` | B -> F | `hit, (len, <name...>)×8` | Kit 8-pad sound names (up to 48 chars each) | `app.c:465-473`, `rhythm-kit.js:322-326` |
| `60` | `0x3C` | F -> B | `pad` (`0..7`) | Request drum editor for kit pad `0..7` | `app.c:1125`, `fm1-bridge.js:313` |
| `61` | `0x3D` | B -> F | `hit, maskLo, maskHi` | Update kit last-hit pad & 8-bit held mask | `app.c:489-492`, `rhythm-kit.js:317,328,372` |
| `62` | `0x3E` | B -> F | `flags` | Set kit flags (`cb_kit_flags`) | `app.c:498` |
| `63` | `0x3F` | B -> F | `shape, edit, pos[8]` | Set kit layout (`shape 0..4`, `edit 0..8`, 8 pad positions `0..31`) | `app.c:493-497`, `rhythm-kit.js:321` |
| `64` | `0x40` | B -> F | `serial, part, parts, step, pitch, gateLo, gateHi, segs(4B each)...` | Polyphonic roll segments (`pitch, start, len, attack`) + detail gate | `app.c:499-515`, `engine-slots.js:484` |
| `65` | `0x41` | B -> F | `slot, kind` | Focus rack `slot` (`0..7`) and engine `kind` (`0..8`) | `app.c:441-464`, `engine-slots.js:457,745` |
| `66` | `0x42` | F <-> B | `slot, kind` | Assign engine `kind` (`1..8`) to rack `slot` (`2..7`) | `app.c:1124`, `engine-slots.js:564-570` |
| `67` | `0x43` | B -> F | `slot, kind` | Open engine picker (`CB_SLOT`) on FM-1 | `app.c:438-440`, `engine-slots.js:681,688` |
| `69` | `0x45` | F -> B | `tokLo, tokHi, pack, ch, slot, dest, inLo, inHi, outLo, outHi` | Save cropped 14-bit region of drum sample to `dest` pad | `app.c:1134-1136`, `rhythm-kit.js:455-470` |
| `70` | `0x46` | B -> F | `tokLo, tokHi, <ascii...>` | Crop save status reply | `app.c:554-556`, `rhythm-kit.js:460` |
| `72` | `0x48` | B -> F | `slot, fields[4\|10]` | Load Bass patch (`slot 2..7`, 4 or 10 fields) | `app.c:434-437`, `engine-slots.js:284` |
| `73` | `0x49` | F -> B | `slot, fields[4\|10]` | Report edited Bass patch from FM-1 (`11B` legacy or `17B` full) | `app.c:813`, `engine-slots.js:612-617` |
| `74` | `0x4A` | B -> F | `slot, kind` (`0..7`) | Configure/allocate FM-1 slot (`0` frees; Formant sends `0`) | `app.c:373-392`, `engine-slots.js:165` |
| `75` | `0x4B` | F -> B | `slot, revLo, revHi, frames(3×7b)` | Resample slot capture finished / clip metadata | `app.c:130,381`, `engine-slots.js:571-585` |
| `76` | `0x4C` | B -> F | `revLo, revHi, blockLo, blockHi, slot` | Request 160-sample block from Resample `slot` (`2..7`) | `app.c:393`, `take-save.js:58` |
| `77` | `0x4D` | F -> B | `revLo, revHi, blockLo, blockHi, slot, pcm(3×7b)...` | Reply with Resample `slot` PCM block | `app.c:171`, `take-save.js:43` |
| `78` | `0x4E` | B -> F | `slot, idLo, idHi, seqLo, seqHi, count(2\|3×7b), [pcm...]` | Hydrate Resample `slot` (`seq 0`=alloc, `seq>=1`=160-sample blocks) | `app.c:396-423`, `take-save.js:80+` |
| `79` | `0x4F` | F -> B | `slot, idLo, idHi, seqLo, seqHi, ok` (`0/1/2`) | Hydrate block ACK | `app.c:422-423` |
| `80` | `0x50` | B -> F | `pack, project, forceReset` | Project change / reset (`forceReset 1` clears even on same ID) | `app.c:358-372`, `engine-slots.js:444,860` |
| `81` | `0x51` | B -> F | `slot, scan, chorus, tone` | Load WTS patch (`slot 1..7`) | `app.c:355-357`, `engine-slots.js:278,447` |
| `82` | `0x52` | F <-> B | `slot, cc, val` (B->F) / `projHi, projLo, slot, cc, val` (F->B) | WTS Track FX / Scan (`22`), Tone (`74`), Chorus (`93`) | `app.c:346-354,728`, `engine-slots.js:261,586-596` |
| `83` | `0x53` | F -> B | `1` | Track protocol capability (`trackProtocol = true`) | `app.c:536`, `fm1-bridge.js:295-297` |
| `84` | `0x54` | F -> B | `slot, ratio, depth, feedback, decay` | Report edited FM patch (`slot 2..7`) | `app.c:819`, `engine-slots.js:622-624` |
| `85` | `0x55` | F -> B | `slot, step, pitch, [scan]` | Set (`10B` SysEx with `scan`) or clear (`9B` SysEx, omit `scan`) per-hit Scan lock | `app.c:705-707`, `engine-slots.js:605-611` |
| `86` | `0x56` | B -> F | `slot, step, pitch, hasScan, scan` | Report detail step Scan lock state | `app.c:528-530`, `engine-slots.js:485` |
| `87` | `0x57` | B -> F | `(type, bars, status)×8` (`24` payload bytes) | Full 8-slot rack summary (`status: 0=empty, 1=idle, 2=focus`) | `app.c:516-527`, `fm1-bridge.js:210` |
| `88` | `0x58` | F -> B / B -> F | `octave` (`0..4`) **(F->B)**; `pack, sample, vel, [start, cutoff, [drive]]` **(B->F)** | F->B (`7B`): keyboard octave; B->F (`9/11/12B`): FM-1 kit one-shot hit | `app.c:95,534`, `split-keyboard.js:33`, `drum-kit.js:27-32` |
| `90` | `0x5A` | F -> B | `tokLo, tokHi, pack, slot, fromLo, fromHi, toLo, toHi` | Request 14-bit zoomed waveform peaks | `app.c:86-88`, `fm1-bridge.js:303-311` |
| `91` | `0x5B` | B -> F | `tokLo, tokHi, pack, slot, fromLo, fromHi, toLo, toHi, peaks[200]` | Zoomed waveform peaks reply | `app.c:337-345`, `fm1-bridge.js:308` |
| `92` | `0x5C` | B -> F | `slot, ratio, depth, feedback, decay` | Load FM patch (`slot 2..7`) | `app.c:428-430`, `engine-slots.js:294` |
| `93` | `0x5D` | B -> F | `genLo, genHi, pad, [peaks[32]]` | Kit pad 16-col miniature waveform (or empty `7B` if no sample) | `app.c:480-488`, `rhythm-kit.js:333` |
| `94` | `0x5E` | B -> F | `<ascii[1..32]>` | Kit project name (follows `59`) | `app.c:476-479`, `rhythm-kit.js:258,327` |
| `95` | `0x5F` | F -> B | `slot, quality, voicing, strum, tone` | Report edited Chord patch (`slot 2..7`) | `app.c:825`, `engine-slots.js:625-627` |
| `96` | `0x60` | B -> F | `slot, quality, voicing, strum, tone` | Load Chord patch (`slot 2..7`) | `app.c:431-433`, `engine-slots.js:299` |
| `97` | `0x61` | F -> B | `slot, stops, speed` | Report edited Organ patch (`slot 2..7`) | `app.c:833`, `engine-slots.js:618-621` |
| `98` | `0x62` | B -> F | `slot, stops, speed` | Load Organ patch (`slot 2..7`) | `app.c:425-427`, `engine-slots.js:289` |
| `99` | `0x63` | F -> B | `localOrgan` (`0` or `1`) | Report local FM-1 Organ page focus | `app.c:2090`, `engine-slots.js:561-563` |
| `100` / `101` | `0x64` / `0x65` | B -> F | `val` (`0..127`) / `64 + delta` (`1..127`) | Local FM-1 Organ Rotor speed abs (`100`) / rel (`101`) | `app.c:330-336`, `engine-slots.js:647-649` |
| `102` | `0x66` | B <-> F | `0..3` (B->F) / `4` (F->B ACK) | Split keyboard: `0`=off, `1`=on, `2`=oct-, `3`=oct+; `4`=octave ACK | `app.c:322-329`, `split-keyboard.js:18,38,55` |
| `104` | `0x68` | B -> F | `sub`: `0`/`1` (open/update +4B), `2` (close), `3` (avail `0/1`), `4` (extras `mask, 6×val`) | Formant state & macros (`CC 23..28`) | `formant-state.h:12-36`, `formant-live.js:38,44,46,53` |
| `105` | `0x69` | F -> B | `control` (`0..9`), `64 + delta` | Formant control delta (`0` preset, `1` vowel, `2` attack, `3` exit, `4..9` macros) | `formant-state.h:38-42` |
| `106` | `0x6A` | F -> B | `1` | View capability advertisement | `app.c:538` |
| `107` | `0x6B` | B <-> F | `sub`: `1` toggle, `2` ink, `3` level, `4` overlay state, `5` native mask, `6` native trim, `7` bench dump, `8` pan, `9` trims report, `10` project trim reset | Buddy Mixer control & telemetry | `mixer-state.h:6-85`, `fm1-bridge.js:169,183-199,279-290` |
| `108` | `0x6C` | B -> F | `kind` (`0..2`), `[param, val]`, `<ascii...>` | LCD band (`0` pending cue, `1` cue result, `2` kit readout `param 0=Start, 1=Cutoff`) | `app.c:544-552`, `engine-slots.js:10,376` |
| `109` | `0x6D` | B <-> F | `127, 1` (F->B cap); `slot, [kind, [mode \| pitch, vel]]` | Live Synth Arp: capability, remote open, mode sync (`0..3`), split/hosted arp notes | `app.c:305-314,537`, `synth-arp.h:39`, `engine-slots.js:137,146,546` |
| `110` | `0x6E` | B -> F | `slot, kind, state` (`0=idle, 1=armed, 2=input, 3=record`) | Recording lane state for FM-1 REC LED | `app.c:297-304`, `engine-slots.js:249` |
| `111` | `0x6F` | B <-> F | `op` (`0..11`), `1, 4, [tag[4], ...]` | Track 2 Bass pilot (`0..4, 8..11`) & Track 2 Picker (`5` open, `6` intent, `7` result) | `app.c:216-267`, `track-two-bass.h:1-149`, `fm1-bridge.js:88,116,121` |
| `112` | `0x70` | F <-> B | `op` (`0/1`), `1, slot, 8, tag[4], [field, val \| state, cfg[5]]` | Hosted Rhythm Track 8 Arpeggiator status & field edit | `hosted-arp-panel.h:24-60`, `hosted-arp-panel.js:4,53-85` |
| `113` | `0x71` | F <-> B | `op` (`0/1` req, `2` reply), `1, tag[4], page, [flags, active, total, occ[5], rows...]` | Read-only Rhythm Packs Browser (`v1`) | `rhythm-packs-controller.h:19`, `rhythm-packs-bridge.js:6,73-84` |

### 3.2 FM-1 Channel MIDI (`app.c` & `engine-slots.js`)

| Status | Dir | Data1 / Data2 | Meaning | Source |
| --- | --- | --- | --- | --- |
| `0x9E` / `0x8E` | F <-> B | `pitch` (`29..103`), `vel` | Primary WTS / selected synth lane Note On/Off (`0x9E` / `0x8E`, Ch 15) | `app.c:948,1036-1038`, `engine-slots.js:628` |
| `0xAF` (`175`) | F -> B | `CC 117`, `1..6` (`+10` on Kit/Drum) | FM-1 transport/take gestures: `1`=REC tap, `2`=PLAY tap, `3`=REC+PLAY, `4/5`=overdub/replace, `6`=hold REC (undo) | `app.c:710-713`, `engine-slots.js:629-630` |
| `0xBE` (`190`) | F <-> B | `CC 22/74/93/120/123`, `val` | Ch 15 CC: `22`=Scan, `74`=Tone, `93`=Chorus (`0..3`), `120`/`123`=All Sound/Notes Off | `app.c:718-720,920-926,950`, `engine-slots.js:261,597`, `fm1-bridge.js:651` |
| `0xBC` (`188`) | B -> F | `CC 123`, `0` | Ch 13 All Notes Off (releases all FM-1 synth arps & engines) | `app.c:906`, `fm1-bridge.js:651` |
| `0xB0` (`176`) | F -> B | `CC 22`, `0..127` | Ch 1 Scan value feedback | `app.c:103`, `engine-slots.js:597` |
| `0x9D` (`141`) | B -> F | `pitch`, `vel` (`>0`) | Ch 14 Note On triggers local Resample take | `app.c:927` |
| `0x92..0x97` / `0x82..0x87` / `0xA2..0xA7` | B -> F | `pitch` (`29..103`), `vel` / `scan` | Ch 3..8 (`slot 2..7`) assigned WTS/Resample Note On/Off & per-hit Scan poly pressure | `app.c:930-947`, `engine-slots.js:228,260` |
| `0x98..0x9C, 0x9F` / `0x88..0x8C, 0x8F` | B -> F | `pitch` (`29..103`), `vel` | Ch 9..13, 16 (`[8,9,10,11,12,15]`) assigned Bass/Chord/FM/Organ notes | `app.c:910-919`, `engine-slots.js:16,131,228` |

---

## 4. Bridge -> Circuit Rhythm / Shared Transport Map

- **Shared Realtime Transport** (`web/engine-slots.js:711-712`, `firmware/app.c:907`):
  - Rhythm -> Bridge -> FM-1 forwards `0xF8` (Clock), `0xFA` (Start), `0xFB` (Continue), and `0xFC` (Stop).
- **Novation File & Settings Protocol (`F0 00 20 29 01 63 ... F7`)** (`web/rhythm-sample.js`, `web/rhythm-kit.js`):
  - `03 40` / `03 41`: Open / close file session (`[64]` / `[65]`).
  - `03 0B [type, [pack, 2]]`: List packs (`type 2`), projects (`type 3`), or samples (`type 5`); Rhythm replies with `03 0B` (count) and `03 0C` (entries).
  - `03 01` / `03 02` / `03 03` / `03 07`: Read or write `.wav` (`type 5`) and `.ncs` (`type 3`) files using 7-bit packed 8 KiB blocks and CRC-32 verification.
  - `49` (`0x49`): Query active Rhythm settings; Rhythm replies with `09` (`data[7..14]` = 8 track MIDI channels, `data[25]` = active pack ID `0..31`).
- **Native Rhythm Track Control (`channels[0..7]`)** (`web/rhythm-kit.js:244,428-453,500-501,559-567`):
  - `144+ch <60> <vel>` / `128+ch <60> 0`: Trigger / release native drum track `0..7`.
  - `176+ch CC 8 <slot>`: Assign sample slot (`0..127`) to Rhythm track.
  - `176+ch CC 22 <start>` & `CC 86 <0>`: Sample Start coarse/fine.
  - `176+ch CC 23 <len>` & `CC 87 <127>`: Sample Length coarse/fine.
  - `176+ch CC 29 <level>`: Native track mixer trim (`Math.round(tracks[i].volume * percent / 100)`).
- **Buddy Play knobs, FM-1 USB host → chosen Rhythm tracks** (`firmware/buddy-play-knobs.h`, no bridge):
  - `176+ch CC 21` Pitch (64 ± 2 semitones), `CC 25` Distortion (Cassette, Compressor, Bloom), `CC 27` LP Filter (Cutoff, Filter Env, Bloom), `CC 28` Resonance, `CC 29` Level (Output × envelope × Mod tremolo), `CC 30` Pan (Chorus spread, Spinner), `CC 31` Reverb send, `CC 32` Delay send.
  - Rhythm knobs in `08blunt.mod`: `AF 80+knob, 64 ± detents` to the FM-1, which turns the matching macro (1–4 Attack, Decay, Sustain, Release; 5–8 Cutoff, Resonance, Filter Env, Bloom). With Sample Rec held, the knobs send `AF 88+knob`: 1 Pitch and 2 Mod slow, 3 and 4 fast, 5 Wash, 6 Echo, 7 Fuzz, 8 Swirl.
  - Rhythm pad keyboard (Note in `08blunt.mod`): channel-6 poly pressure `A5 24..48 vel` / `A5 127 63|65` from the module to the FM-1, played as notes two octaves below the FM-1's keys on the same tracks.
  - `176+ch CC 12` Playback Mode per preset: `2` Loop for sustaining presets, `1` Gated otherwise; a mono preset plays only on the lowest chosen track (`firmware/buddy-play-direct.h`, flags in `firmware/buddy-play-names.h`).
- **Formant (Track 8) & Scan Forwarding**:
  - `F0 00 20 29 00 60 10 0B F7`: Card `engstatus` probe for Formant on Track 8 (`web/formant-live.js:4,55`).
  - `144+ch` / `128+ch` & `176+ch CC 8, 21..28`: Live Formant notes, preset (`CC 8`), Vowel (`CC 21`), Attack (`CC 22`), and extra macros (`CC 23..28`, `web/formant-live.js:32,39,66-81`).
  - `176+ch CC 22 <val>`: Stock Rhythm Start CC forwarded to FM-1 as Scan when not intercepted (`web/scan-midi.js:3-7`, `web/fm1-bridge.js:439`).

---

## 5. Physical vs. ABI Gaps

1. **Macro encoder push / hold not in CR module ABI (`02cbgrid.mod`)**:
   - `input(uint8_t *leds, uint32_t kind, uint32_t index, uint32_t value)` (`rhythm-companion/grid.c:658`) only receives `kind == 1` (pads), `kind == 2` (buttons), and `kind == 5` (relative encoder turns). The Arrhythmia module host ABI (build 7474) does not expose macro encoder push or hold events to modules, so encoder gestures rely on holding a pad or button (`Mixer`, `Patterns`, `Record`, or a track button) while turning an encoder.
2. **Module RAM & host word constraints**:
   - `02cbgrid.mod` must fit its state in `<= 0x3D0 - MC_RAM` (`rhythm-companion/grid.c:68`) and communicates with the host exclusively via `MC_ABI >= 3/4` words (`4` `note_port`, `5` `param`, `6` `ui`, `7` `midi`, `rhythm-companion/grid.c:134-146`).
3. **Live drum 7 (`t == 6`) legacy exclusion**:
   - `#define MC_NOTE_REC (t==6u ? 0u : 1u)` (`rhythm-companion/grid.c:6`) keeps live drum 7 out of the legacy synth lane; Buddy Grid routes its edits via `0xA2` / `0xA3` (`grid.c:184-185`, `web/engine-slots.js:756-767`).
4. **Native drum per-hit locks**:
   - Native Rhythm drum tracks only expose base Start/Length (`CC 22`/`23`) and velocity (`DRUM_VELOCITY`); per-hit Start, Cutoff, and Drive locks live in the Bridge's 16-sound kit and FM-1 kit renderer (`SysEx 88`), not in `02cbgrid.mod` (`docs/PARAMETER_LOCKS.md:27,32,58`).
5. **FM-1 remote SysEx `F0 7D 4C 43`**:
   - Sent by the bridge (`web/rhythm-kit.js:387-388`) to pulse FM-1's HOME button; handled in the FM-1 platform/SDK layer rather than `firmware/app.c`.

---

## 6. On the powered hub (no bridge)

With the FM-1 hosting the Rhythm, nothing translates Buddy Grid's words, so the FM-1 answers the ones it can itself. Everything else in section 2 needs the bridge today; the hub roadmap tracks them.

For `AF 120` (Verse/Fill), the FM-1 skips a queued launch at the bar boundary when a synth take is armed, waiting for its first key, or recording. The current section and take remain live and the FM-1 reports **Recording - Live: Verse/Fill**. Finishing REC before the boundary permits the launch. The Rhythm module is output-only: its LEDs can advance even when the FM-1 refuses, as on the bridge. If so, after REC ends, cue the section the FM-1 kept live and let a bar pass to reconcile the Rhythm LEDs, then cue the desired section again.

| Word | What the FM-1 does on the hub | Source |
| --- | --- | --- |
| `AF 95 1` | Opens or closes the Buddy Mixer | `firmware/hub-controls.h` |
| `AF 94 slot*8+ink` | That slot's colour on the mixer | `firmware/hub-controls.h` |
| `AF 80..87`, `AF 96`, `AF 111`, Mixer open | Slot level. The kit's fader sends `CC 29` to each intended native track (excluding hosted Formant), its saved Level times the fader. A verified project map, valid unique non-project target channels (including no overlap with excluded tracks), and room for the whole fanout are required. Otherwise the Mixer displays a refusal and leaves all levels unchanged. | `firmware/hub-controls.h`, `direct_native_trim` |
| `AF 48..55`, Mixer open | Pan of a WTS slot | `firmware/hub-controls.h` |
| `AF 93`, Mixer open | Closes the mixer | `firmware/hub-controls.h` |
| `AF 111`, Mixer closed, FM-1 Organ page | That organ's Rotor speed (not saved with the project) | `firmware/hub-controls.h` |
| `CC 123` from Buddy Grid (double-tap Stop) | Silences the FM-1, then sends `CC 123` on all 16 Rhythm channels once | `firmware/hub-controls.h` |
| `F0 00 20 29 00 60 10 0B F7` to the Rhythm, once Buddy Grid speaks and after a pack change | The Arrhythmia engine status: Track 8 is Formant only when the stock Formant engine is loaded, stable and published for the pack (the bridge's checks) | `firmware/hub-formant.h` |
| `AF 119 15` (Sample + 8) with Formant on Track 8 | Reads the project if needed, then opens the FM-1's Formant page on Track 8's slot (preset), Tune (Vowel) and Start (Attack) | `firmware/hub-formant.h` |
| `AF 96`/`80`, `AF 111`/`81`, `AF 82..87`, `A5`, Formant open, Mixer closed | Track 8's CC 21, 22 and 23..28, and its notes, on Track 8's channel; the FM-1's knobs and SEL send the same (CC 8 for the preset). New edits and attacks require a confirmed unique track channel (not disabled or the project channel); existing notes release on their original routed channel. Identical accepted Formant channel/pitch from both keyboards or a part shares one wire gate; only its final owner sends Note Off, with the same pending-release safety. Shared incoming macro messages cannot name Formant; an ambiguous relative baseline needs a fresh unique-channel observation. A macro past Attack waits until the Rhythm has sent its value. `AF 92 7` / FM-1 ARP opens the hosted arpeggiator; clocked live gates use an independent native ledger source while the part retains its own gates. Mode/channel/project boundaries retire held keys. Stopped parts SAVE persists the order as a hosted marker and mode in the empty Track 8 rack entry; recall waits for confirmed Formant ownership and never initiates playback. | `firmware/hub-formant.h` |
| Note grid on Track 8 with the Rhythm's Formant (no FM-1 engine on Track 8) | Track 8's part is kept by the FM-1 (rack slot 7) and its roll opens; the Rhythm's clock plays it on Track 8's channel, the FM-1 keys play Track 8 from the Formant page or its roll, and Sample returns to the Formant page | `firmware/hub-parts.h`, `firmware/hub-formant.h` |
| `A5 24..48 vel` on a selected Drum Kit engine (Tracks 3–8), or that slot's local part notes | Native drum row by pitch, note 60. Only confirmed unique enabled non-project native channels receive new attacks. The shared native note ledger preserves each accepted pad/part voice's actual channel until release, retries offs after busy USB, and forgets routes on a disconnected link; a dropped attack never sends a guessed release. | `firmware/hub-engines.h`, `firmware/hub-formant.h` |
| `AF 92 1` (Mixer + Note on Track 2), FM-1 ARP | On the standalone hub, the armed Track 2 Bass opens its own ARP overlay; SELECT edits its existing clocked Bass order, not the WTS or another Bass lane. The existing parts rack saves that patch. The bridge pilot stays unchanged. | `firmware/hub-controls.h`, `firmware/bass-arp-panel.h` |
| `A5 24..48 vel` and standalone part playback, local WTS/Bass/Chord/FM/Organ | The split keyboard remains a live hand (Bass has a distinct pad owner). Part notes use the engine sequencer gate, not the live ARP chord; a same-pitch release on either keyboard cannot shorten a part gate, and vice versa. Overlapping sequenced gates retain the note until their final release. Local engine reassignment retires its old sequencer gates. | `firmware/hub-engines.h`, `firmware/hub-parts.h` |
| `A5 24..48 vel`, `A5 127 63/65`, Track 2 in front | Track 2's keyboard plays its WTS, or its Bass once Track 2 is the Bass | `firmware/hub-engines.h` |
| `AF 108 7` (Track 2 held), Track 2 in front | The FM-1's Track 2 picker (Wavetable or Bass). SELECT browses, SEL switches on the FM-1 at once, HOME or SEQ leaves it unchanged. The Bass keeps its edits and its separate phrase for the next switch. On the hub FM-1 REC records it from either physical keyboard; it is independent of the WTS part and Verse/Fill. Switch finishes an active pass without a native WTS commit | `firmware/hub-engines.h`, `t2_pick_input` |
| FM-1 REC / REC+PLAY / hold REC, Track 2 Bass in front | Arm (or end), input-trigger, or undo the take. Play either keyboard while Rhythm is in the Sample keyboard view. `AF 118` (Rhythm native WTS REC) and its Note-grid edits do not edit the Bass take; the FM-1 says **Use FM-1 REC for Bass**. Explicit stopped SAVE keeps both takes in the same project’s CB Parts file (v2 flag bit 4 adds the Bass record; older firmware cannot read this flagged generation). | `firmware/hub-parts.h`, `firmware/hub-parts-file.h` |
| `AF 56..66` | The kit layout (pad positions, shape, edit), shown on the Finger Drums page. The FM-1 keeps the last layout Buddy Grid saved | `firmware/hub-controls.h` |
| `AF 112 16` (idle kit in front) after the Rhythm's link came back | The FM-1 puts the saved layout back into Buddy Grid: SDK reads (`7D`) of its status, header and table, then writes (`04`) of the table and the image CRC, read back, then a restart (`05`), once a link, as the bridge's kitControl does. SAVE (on a Tracks 2-8 page or Finger Drums) also keeps it in the project's parts file on the card, read back with the parts | `firmware/hub-layout.h` |
| `AF 75 1` (Rhythm Buddy Grid Save / exit) | After the module drains queued edits, explicit stopped SAVE uses the same confirmed-project CB Parts path as FM-1 SAVE regardless of FM-1 view. Busy/unsafe transport, active capture or recording, the song-name modal (including held exit controls), and unconfirmed or queued projects refuse without replay. Projects exit sends no Save word. Does not commit the native Rhythm project or a new Resample WAV. | `firmware/hub-engines.h`, `firmware/hub-parts-file.h` |
| FM-1 kit page: K1, REC, REC + PLAY, REC held, PLAY (`AF 117 11..16` over the bridge) | As the bridge's kitGesture: K1 picks Overdub or Replace, REC arms or disarms, REC + PLAY arms and starts, REC held finishes the pass; the FM-1 reads Buddy Grid's status, writes the new capture flags into its table with the layout, and restarts it (no restart when the mode is already set). PLAY is the row below. `AF 116` keeps the last kit sound for the table | `firmware/hub-layout.h` |
| FM-1 PLAY, any page (`AF 117 2` over the bridge) | With the Rhythm stopped, the FM-1 leads: it sends Start (`FA`), then a clock (`F8`) at the last tempo observed from the Rhythm's clock (120 BPM if unknown), and feeds the same clock to its own LEDs, Bass and parts; PLAY again sends Stop (`FC`). Realtime from the Rhythm is ignored meanwhile, except its Stop, which ends the lead. While the Rhythm runs on its own clock (a Start, clocks with no Start, or Buddy Grid's playing bit in `AF 112`), PLAY says "Stop on the Rhythm" (a Stop from outside doesn't stop it, #729) | `firmware/hub-transport.h` |
| `AF 109 1` (the Rhythm's REC) and `AF 109 3`, Tracks 2-8 synth in front | Arms or ends a pass of that track's part, as FM-1 REC does: recording at once while playing, otherwise at Start (`web/engine-slots.js` record() over the bridge). The focused part records both physical FM-1 keys and the Rhythm's split keyboard (A5); the first key from either face starts an INPUT-armed pass, and each recorded source closes its own gate even at a shared pitch. Stop and focus changes finalize the held gates | `firmware/hub-parts.h` |
| Assigned Resample (kind 3), `AF 109 1/3`, `A5` and Note grid | FM-1 REC or Rhythm REC records the note sequence, not audio; ENV on the FM-1 audio page captures the WAV. Note opens the roll; Sample returns to the audio page. The roll keys audition the assigned take, and part notes retrigger PCM without the synth-gate voice limit. Refuse concurrent capture/record on the same slot. Stopped SAVE on Resample verifies the WAV first; SAVE on the roll then stores notes and the verified file reference in CB Parts. A fresh stopped load restores the assigned audio only if its exact size and CRC match; legacy or missing/changed references require explicit WAV selection. | `firmware/hub-parts.h`, `firmware/hub-engines.h`, `firmware/app.c` |
| FM-1 roll SEL on a selected note (Go CR, SysEx 91 over the bridge), Tracks 3-8 | Restarts Buddy Grid in that track's Note view at the note's page and pitch window, with the bar's notes in the window lit (mode 6 in the module's table, as `web/jacquard-record.js` view() writes it); refused while Rhythm pads are held | `firmware/hub-layout.h` |
| `AF 112` | The kit state flags (Replace, play, capture) on the Finger Drums page | `firmware/hub-controls.h` |
| `AF 110 1..2` | The kit's bar count on the mixer's rack | `firmware/hub-controls.h` |
| `AF 113/114/116/119 1..8`, `CF` | Drum waveform and Finger Drums names (read-only) | `firmware/direct-rhythm.h` |
| `AF 67` (Buddy Grid open) | The applied project (#1048). A value that differs from the last one is an applied notice, as the Rhythm's Program Change, so after a replug the FM-1 knows the project without a reselect. An unchanged value only confirms; the first value after a queued request (`CF 64+`) when none was known is not proof; a pack change in the settings reply waits for a fresh value. [Compiled hub regression](../tests/linked/test_hub_applied_project_beacon.py) | `firmware/direct-rhythm.h` |
| Native track `CC 8`, `CC 22`, `CC 23` from Rhythm | A changed visible sample retires its old waveform until a fresh row tap, without initiating an unsolicited SD read (even during Play). On a shared channel an incoming sample CC cannot identify its row: affected samples (and a shared Formant preset) stay unknown until a unique observation or an applied project reload, and no guessed WAV is read. On a confirmed project/map, coarse Start and Length mirror only the uniquely identified row; fine `CC 86/87` never replace the coarse markers. This is display state, not an FM-1-to-Rhythm edit. [Compiled hub regression](../tests/linked/test_hub_live_wave_controls.py) | `firmware/direct-rhythm.h` |
| FM-1 K1/K2 on a verified ordinary native drum waveform (Tracks 1–7) | Live Start (CC 22, then fine CC 86 = 0) and Length (CC 23, then fine CC 87 = 127), on that track's confirmed unique channel only. Each changed marker is transmitted with its own fine reset; the whole knob gesture must fit USB send room before local markers move. Unknown/unchecked wave, stale selection, shared/project channel, SD session, Buddy Play voice or Track 8 refuses. No card write or automatic save. [Compiled hub regression](../tests/linked/test_hub_drum_trim_out.py) | `firmware/direct-rhythm.h` |
| FM-1 SEL or EDIT on a verified ordinary native drum waveform (Tracks 1–7) | Browse that pack's samples read-only. PLAY auditions the selected WAV through the FM-1's local sampler, never swaps the Rhythm's slot or starts transport. SEL rechecks the active pack and unique channel (settings request), confirms the tracked project, original slot and verified row, then sends one live CC 8 and reads the new waveform. Back, changing the selection while settings are pending, stale target, running transport or a recent external clock without confirmed Stop, lost link, or busy USB refuses without an assignment or SD write. [Compiled hub regression](../tests/linked/test_hub_drum_sample_picker.py) | `firmware/direct-rhythm.h`, `firmware/app.c` |
| `AB 124..126`, `AF 80..95`, `A5`, `AF 48..55` while 08blunt.mod's beacon is live | Buddy Play. Held Mixer on a selected voice controls Buddy Play Output; on an unselected native track it sends CC 29 only on its confirmed unique enabled non-project channel. Shared channels or busy USB refuse without advancing the level or replaying the turn. Same-pack settings changes leave unchanged safe voice routes sounding; changed selected routes release their old notes before re-preparing on proven unique channels. An unsafe voice set parks until a fresh safe settings reply; no held-key replay or extra SD read, including on knob recall completion. | `firmware/buddy-play-direct.h`, `firmware/direct-rhythm.h` |
