"""Project requests, saved-file readback, and MIDI diagnostics for paired Packs."""
import hashlib
from time import monotonic

from live_usb_bridge import encode_midi_bytes_to_usb_packets
from paired_packs import PairedPacksSession

NOVATION_FILE_PREFIX = [240, 0, 32, 41, 1, 99, 3]
SETTINGS_QUERY = [240, 0, 32, 41, 1, 99, 73, 247]
SETTINGS_HEADER = [240, 0, 32, 41, 1, 99, 9]
PROJECT_SIZE = 0x29484
PATTERN_START = 0x2E4
TRACK_STRIDE = 0x5140
PATTERN_STRIDE = 0xA28


def decode_usb_midi_packets(packets):
    """Decode cable-0 4-byte USB-MIDI hex packets into complete MIDI messages."""
    partial = bytearray()
    for packet in packets:
        pkt = bytes.fromhex(packet)
        if len(pkt) != 4 or (pkt[0] >> 4) != 0:
            continue
        cin = pkt[0] & 0x0F
        if cin == 0x0F and pkt[1] in (248, 250, 251, 252):
            yield [pkt[1]]
        elif cin in (0x04, 0x05, 0x06, 0x07):
            body = pkt[1:4 if cin == 0x04 else cin - 3]
            if body and body[0] == 240:
                partial.clear()
            if partial or (body and body[0] == 240):
                partial.extend(body)
                if cin != 0x04:
                    if partial[-1] == 247:
                        yield list(partial)
                    partial.clear()
        elif cin in (0x0C, 0x0D):
            yield [pkt[1], pkt[2]]
        elif cin in (0x08, 0x09, 0x0A, 0x0B, 0x0E):
            yield [pkt[1], pkt[2], pkt[3]]


def _hex_digits(value):
    return [(value >> (4 * shift)) & 0x0F for shift in range(7, -1, -1)]


def _nibbles(values):
    out = 0
    for v in values:
        if v >= 16:
            raise ValueError("Invalid nibble in Rhythm file header")
        out = out * 16 + v
    return out


def _unpack_7bit(data):
    out = bytearray()
    for i in range(0, len(data), 8):
        hdr = data[i]
        for j in range(1, 8):
            if i + j >= len(data):
                break
            out.append(data[i + j] | (((hdr >> (j - 1)) & 1) << 7))
    return bytes(out)


def extract_ruse_expected_notes(image, channels=None):
    """Extract unique (channel, note) pairs with velocity > 0 from a RUSE v1 project image."""
    if len(image) != PROJECT_SIZE or image[:4] != b"RUSE":
        raise ValueError("Expected a valid RUSE project image")
    ch_map = list(channels) if channels is not None else list(range(8))
    notes = set()
    for track in range(8):
        ch = (ch_map[track] if track < len(ch_map) else track) & 0x0F
        for pat in range(8):
            base = PATTERN_START + track * TRACK_STRIDE + pat * PATTERN_STRIDE
            for step_idx in range(32):
                step = image[base + step_idx * 8:base + (step_idx + 1) * 8]
                if (step[2] & 63) and 1 <= step[3] <= 127:
                    notes.add((ch, step[0] & 0x7F))
    return [list(pair) for pair in sorted(notes)]


def _normalize_expected_notes(expected_notes):
    if not expected_notes:
        return set()
    return {(int(ch) & 0x0F, int(note) & 0x7F) for ch, note in expected_notes}


class BenchPacksSession(PairedPacksSession):
    """PairedPacksSession extended with page navigation and Buddy Backbeat project verification."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.state.update(page=0, total_packs=0, requested_project=None, saved_project=None, playback=None)

    def close(self):
        super().close()
        self.state.update(requested_project=None, saved_project=None, playback=None)

    def _update_map(self, requests, expected_op):
        reply = super()._update_map(requests, expected_op)
        self.state.update(page=reply[11], total_packs=reply[14])
        return reply

    def _observe_packets(self, packets):
        messages = list(decode_usb_midi_packets(packets))
        for msg in messages:
            if msg in ([250], [251], [252]):
                self.state["transport_state"] = "Stopped" if msg == [252] else "Playing"
                self.transport_uncertain = False
                if self.adapter:
                    self._post("rhythm", msg)
        return messages

    def _pump_until(self, predicate, timeout_s=4.0, step_ms=50):
        deadline = monotonic() + timeout_s
        while monotonic() < deadline:
            for msg in self._observe_packets(self.guest.tick(step_ms)):
                if predicate(msg):
                    return msg
        return None

    def _send_and_wait(self, message, predicate, timeout_s=4.0, tick_ms=100):
        self.trace.append({"source": "Bench → rhythm", "data": bytes(message).hex(" ")})
        packets = self.guest.send_usb_midi(encode_midi_bytes_to_usb_packets(message), tick_ms=tick_ms)
        for msg in self._observe_packets(packets):
            if predicate(msg):
                return msg
        found = self._pump_until(predicate, timeout_s=timeout_s)
        if found is None:
            raise TimeoutError("Rhythm guest did not reply in time")
        return found

    def _ensure_stopped(self):
        if self.state.get("transport_state") != "Stopped":
            state = self.transport("stop")
            if state.get("transport_state") != "Stopped":
                return state
        return None

    def _query_settings(self):
        reply = self._send_and_wait(
            SETTINGS_QUERY,
            lambda m: len(m) >= 27 and m[:7] == SETTINGS_HEADER and m[-1] == 247,
        )
        return {"active_pack": reply[25], "channels": list(reply[7:15])}

    def _begin_file_session(self):
        reply = self._send_and_wait(
            [*NOVATION_FILE_PREFIX, 64, 247],
            lambda m: len(m) >= 8 and m[:7] == NOVATION_FILE_PREFIX and m[7] in (4, 5),
        )
        if reply[7] == 5:
            code = reply[19] if len(reply) > 19 else 0
            raise PermissionError(f"The Rhythm refused the SD file session ({code:02X}).")

    def _end_file_session(self):
        msg = [*NOVATION_FILE_PREFIX, 65, 247]
        self.trace.append({"source": "Bench → rhythm", "data": bytes(msg).hex(" ")})
        self._observe_packets(self.guest.send_usb_midi(encode_midi_bytes_to_usb_packets(msg), tick_ms=50))

    def _read_directory(self, pack=None, file_type=None):
        if file_type is None:
            file_type = 2 if pack is None else 5
        is_packs = pack is None
        self._begin_file_session()
        try:
            cmd = [*NOVATION_FILE_PREFIX, 11, file_type, *([] if is_packs else [pack, 2]), 247]
            self.trace.append({"source": "Bench → rhythm", "data": bytes(cmd).hex(" ")})
            packets = self.guest.send_usb_midi(encode_midi_bytes_to_usb_packets(cmd), tick_ms=100)
            expected = None
            entries = {}
            deadline = monotonic() + 6.0
            while True:
                for msg in self._observe_packets(packets):
                    if len(msg) < 10 or msg[:7] != NOVATION_FILE_PREFIX or msg[8] != file_type:
                        continue
                    if not is_packs and msg[9] != pack:
                        continue
                    if msg[7] == 11:
                        expected = msg[9] if is_packs else (msg[10] + 128 * msg[11])
                    elif msg[7] == 12:
                        slot = msg[9] if is_packs else msg[10]
                        raw_name = bytes(msg[(10 if is_packs else 11):-1]).split(b"\x00", 1)[0]
                        name = raw_name.decode("ascii", errors="replace")
                        if name and slot < (32 if is_packs else 128):
                            entries[slot] = {"slot": slot, "name": name}
                if expected is not None and len(entries) >= expected:
                    return [entries[k] for k in sorted(entries)]
                if monotonic() >= deadline:
                    raise TimeoutError("Incomplete Rhythm directory read")
                packets = self.guest.tick(50)
        finally:
            self._end_file_session()

    def _read_project_bytes(self, pack, slot):
        self._begin_file_session()
        try:
            open_msg = [*NOVATION_FILE_PREFIX, 1, 0, 0, 0, 0, 0, 0, 0, 0, 3, pack, slot, 2, 247]
            hdr = self._send_and_wait(
                open_msg,
                lambda m: len(m) >= 29 and m[:7] == NOVATION_FILE_PREFIX and m[7] in (1, 5)
                and (m[7] == 5 or (m[16] == 3 and m[17] == pack and m[18] == slot)),
            )
            if hdr[7] == 5:
                code = hdr[19] if len(hdr) > 19 else 0
                raise PermissionError(f"The Rhythm refused reading project {slot + 1} ({code:02X}).")
            declared = _nibbles(hdr[20:-1])
            if declared < 64 or declared > 12 * 1024 * 1024:
                raise ValueError(f"Unexpected Rhythm project size {declared}")
            chunks = bytearray()
            block = 0
            while True:
                pkt_msg = [*NOVATION_FILE_PREFIX, 2, *_hex_digits(block), 247]
                reply = self._send_and_wait(
                    pkt_msg,
                    lambda m: len(m) >= 21 and m[:7] == NOVATION_FILE_PREFIX and m[7] in (2, 3)
                    and m[16] == 3 and m[17] == pack and m[18] == slot,
                    timeout_s=5.0,
                    tick_ms=60,
                )
                chunks.extend(_unpack_7bit(reply[20:-1]))
                if reply[7] == 3:
                    break
                block += 1
            return bytes(chunks[:declared])
        finally:
            self._end_file_session()

    def turn_page(self, direction):
        if not self.state["session_open"]:
            raise RuntimeError("Open a paired Packs session before turning pages")
        if direction not in ("next", "prev"):
            raise ValueError("Direction must be next or prev")
        page = self.state.get("page", 0)
        total = self.state.get("total_packs", 0)
        rows = self.state.get("packs") or []
        if direction == "next" and (page + 1) * 4 >= total:
            self.state.update(status="Blocked", detail="No next page of packs.")
            return self.snapshot()
        if direction == "prev" and page <= 0:
            self.state.update(status="Blocked", detail="Already on the first page of packs.")
            return self.snapshot()
        if not rows:
            self.state.update(status="Blocked", detail="Refresh the pack list before turning pages.")
            return self.snapshot()
        try:
            slots = [row["slot"] for row in rows]
            hi = self.state.get("highlighted_slot")
            cursor = slots.index(hi) if hi in slots else 0
            steps = (len(rows) - cursor) if direction == "next" else (cursor + 1)
            delta = "1" if direction == "next" else "-1"
            requests, _ = self._fm([*(["turn SELECT " + delta + " 20"] * steps), "wait 30"])
            self._update_map(requests, 0)
            self.state.update(
                status="Passed",
                detail=f"Showing page {self.state['page'] + 1} ({len(self.state['packs'])} of {self.state['total_packs']} packs).",
            )
            return self.snapshot()
        except (RuntimeError, ValueError, OSError, TimeoutError) as exc:
            return self._failure(exc)

    def load_buddy_backbeat(self):
        if not self.state["session_open"]:
            raise RuntimeError("Open a paired Packs session before loading Buddy Backbeat")
        self.state.update(requested_project=None, saved_project=None, playback=None)
        blocked = self._ensure_stopped()
        if blocked:
            return blocked
        try:
            settings = self._query_settings()
            active_pack = settings["active_pack"]
            packs = list(self.state.get("packs") or [])
            if not packs:
                packs = self._read_directory(pack=None, file_type=2)
            ordered = []
            seen = set()
            for candidate in ([active_pack] if active_pack < 32 else []) + [
                p["slot"] for p in packs if "buddy" in p["name"].lower()
            ] + [p["slot"] for p in packs]:
                if candidate not in seen:
                    seen.add(candidate)
                    ordered.append(candidate)
            target = None
            for pack_id in ordered:
                projects = self._read_directory(pack=pack_id, file_type=3)
                for proj in projects:
                    if "buddy backbeat" in proj["name"].lower():
                        target = (pack_id, proj["slot"], proj["name"])
                        break
                if target:
                    break
            if not target:
                self.state.update(status="Blocked", detail="Buddy Backbeat was not found on the Rhythm card.")
                return self.snapshot()
            pack_id, proj_slot, proj_name = target
            if active_pack != pack_id:
                bank_msg = [0xBF, 0, pack_id]
                self.trace.append({"source": "Bench → rhythm", "data": bytes(bank_msg).hex(" ")})
                self._observe_packets(self.guest.send_usb_midi(encode_midi_bytes_to_usb_packets(bank_msg), tick_ms=100))
            pc_msg = [0xCF, proj_slot]
            self.trace.append({"source": "Bench → rhythm", "data": bytes(pc_msg).hex(" ")})
            pkts = self.guest.send_usb_midi(encode_midi_bytes_to_usb_packets(pc_msg), tick_ms=200)
            # Echoed Program Change is only a request diagnostic. It cannot
            # establish which saved slot actually reached the playback engine.
            self._observe_packets(pkts)
            self.state["requested_project"] = {"pack": pack_id, "slot": proj_slot,
                                               "name": "Buddy Backbeat"}
            result = self.readback_project()
            if result["status"] == "Passed":
                self.state.update(status="Blocked",
                    detail=f"Requested '{proj_name}' and verified its saved file. "
                           "The Rhythm has not provided active-project proof.")
            return self.snapshot()
        except PermissionError as exc:
            self.state.update(status="Blocked", detail=str(exc))
            return self.snapshot()
        except (RuntimeError, ValueError, OSError, TimeoutError) as exc:
            return self._failure(exc)

    def readback_project(self):
        if not self.state["session_open"]:
            raise RuntimeError("Open a paired Packs session before reading a saved project")
        self.state.update(saved_project=None, playback=None)
        target = self.state.get("requested_project")
        if target is None:
            self.state.update(status="Blocked", detail="Request a project before reading its saved file.")
            return self.snapshot()
        blocked = self._ensure_stopped()
        if blocked:
            return blocked
        try:
            settings = self._query_settings()
            pack_id, slot = target["pack"], target["slot"]
            if pack_id >= 32 or settings["active_pack"] != pack_id:
                self.state.update(requested_project=None, status="Blocked",
                                  detail="The Rhythm did not confirm the requested pack.")
                return self.snapshot()
            image = self._read_project_bytes(pack_id, slot)
            if len(image) != PROJECT_SIZE or image[:4] != b"RUSE":
                self.state.update(status="Blocked", detail="Readback did not return a valid saved Rhythm project.")
                return self.snapshot()
            name = image[16:48].split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()
            if name.casefold() != target["name"].casefold():
                self.state.update(status="Blocked",
                                  detail=f"Saved project is '{name}', expected '{target['name']}'.")
                return self.snapshot()
            info = {
                "pack": pack_id,
                "slot": slot,
                "name": name,
                "size": len(image),
                "sha256": hashlib.sha256(image).hexdigest(),
                "tracks": list(image[0x28CEC:0x28CEC + 8]),
                "channels": settings["channels"],
                "expected_notes": extract_ruse_expected_notes(image, settings["channels"]),
            }
            self.state.update(active_slot=pack_id, saved_project=info, status="Passed",
                detail=f"Read saved project '{name}' (Pack {pack_id + 1}, Slot {slot + 1}). "
                       "This does not verify the active project.")
            return self.snapshot()
        except PermissionError as exc:
            self.state.update(status="Blocked", detail=str(exc))
            return self.snapshot()
        except (RuntimeError, ValueError, OSError, TimeoutError) as exc:
            return self._failure(exc)

    def verify_playback(self, passes=2, expected_notes=None):
        if not self.state["session_open"]:
            raise RuntimeError("Open a paired Packs session before verifying playback")
        if passes < 1:
            raise ValueError("passes must be at least 1")
        self.state["playback"] = None
        saved = self.state.get("saved_project")
        if not saved:
            self.state.update(status="Blocked", detail="Read the requested saved project before checking playback.")
            return self.snapshot()
        blocked = self._ensure_stopped()
        if blocked:
            return blocked
        clocks_per_pass = []
        note_ons_per_pass = []
        observed_per_pass = []
        completed_passes = 0
        raw_expected = saved.get("expected_notes") if expected_notes is None else expected_notes
        expected_set = _normalize_expected_notes(raw_expected)
        try:
            active_pack = self._query_settings()["active_pack"]
            active_slot = self.state.get("active_slot")
            if active_pack != saved.get("pack") or (active_slot is not None and active_slot != saved.get("pack")):
                self.state.update(
                    requested_project=None,
                    saved_project=None,
                    playback={
                        "passes": passes,
                        "transport_passes": 0,
                        "clocks_per_pass": [],
                        "note_ons_per_pass": [],
                        "expected_notes": [list(pair) for pair in sorted(expected_set)],
                        "observed_notes_per_pass": [],
                        "verified": False,
                    },
                    status="Blocked",
                    detail="The Rhythm changed packs. Read the requested project again.",
                )
                return self.snapshot()
            req = self.state.get("requested_project")
            if req is not None and (req.get("pack") != saved.get("pack") or req.get("slot") != saved.get("slot")):
                self.state.update(
                    playback={
                        "passes": passes,
                        "transport_passes": 0,
                        "clocks_per_pass": [],
                        "note_ons_per_pass": [],
                        "expected_notes": [list(pair) for pair in sorted(expected_set)],
                        "observed_notes_per_pass": [],
                        "verified": False,
                    },
                    status="Blocked",
                    detail="Saved project does not match the requested slot. Read the requested project again.",
                )
                return self.snapshot()
            for _ in range(passes):
                play_state = self.transport("play")
                if play_state.get("transport_state") != "Playing":
                    break
                msgs = self._observe_packets(self.guest.tick(250))
                clocks = sum(1 for m in msgs if m == [248])
                notes = [(m[0] & 0x0F, m[1] & 0x7F) for m in msgs if len(m) == 3 and (m[0] & 0xF0) == 0x90 and m[2] > 0]
                clocks_per_pass.append(clocks)
                note_ons_per_pass.append(len(notes))
                observed_per_pass.append(notes)
                stop_state = self.transport("stop")
                if stop_state.get("transport_state") != "Stopped":
                    break
                completed_passes += 1

            verified = False
            status = "Blocked"
            if completed_passes != passes:
                detail = f"Transport only completed {completed_passes}/{passes} Play/Stop passes."
            elif not all(note_ons_per_pass):
                detail = "At least one pass emitted no note-on events. Transport alone is not playback proof."
            elif not expected_set:
                detail = "MIDI notes observed. They are not yet verified against the intended project's pattern."
            elif len({tuple(evs) for evs in observed_per_pass}) != 1:
                detail = f"Playback note-on pattern differed across {passes} passes."
            elif set(observed_per_pass[0]) != expected_set:
                detail = (
                    f"Playback note-on pattern {sorted(set(observed_per_pass[0]))} "
                    f"did not match expected project pattern {sorted(expected_set)}."
                )
            else:
                verified = True
                status = "Passed"
                detail = (
                    f"Verified {completed_passes}/{passes} Play/Stop passes matching expected project pattern "
                    f"({sum(note_ons_per_pass)} note-ons across {len(expected_set)} expected note(s))."
                )

            self.state["playback"] = {
                "passes": passes,
                "transport_passes": completed_passes,
                "clocks_per_pass": clocks_per_pass,
                "note_ons_per_pass": note_ons_per_pass,
                "expected_notes": [list(pair) for pair in sorted(expected_set)],
                "observed_notes_per_pass": [[list(pair) for pair in evs] for evs in observed_per_pass],
                "verified": verified,
            }
            self.state.update(status=status, detail=detail)
            return self.snapshot()
        except (RuntimeError, ValueError, OSError, TimeoutError) as exc:
            return self._failure(exc)
