"""Buddy Backbeat project load, active-project readback, page navigation, and repeatable playback."""
import hashlib
from time import monotonic

from live_usb_bridge import encode_midi_bytes_to_usb_packets
from paired_packs import PairedPacksSession

NOVATION_FILE_PREFIX = [240, 0, 32, 41, 1, 99, 3]
SETTINGS_QUERY = [240, 0, 32, 41, 1, 99, 73, 247]
SETTINGS_HEADER = [240, 0, 32, 41, 1, 99, 9]
PROJECT_SIZE = 0x29484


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


class BenchPacksSession(PairedPacksSession):
    """PairedPacksSession extended with page navigation and Buddy Backbeat project verification."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.state.update(page=0, total_packs=0, active_project=None, active_project_slot=None, playback=None)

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
            elif len(msg) == 2 and msg[0] == 0xCF and msg[1] < 64:
                self.state["active_project_slot"] = msg[1]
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
            confirmed = any(m == [0xCF, proj_slot] for m in self._observe_packets(pkts))
            if not confirmed:
                confirmed = self._pump_until(lambda m: m == [0xCF, proj_slot], timeout_s=1.0) is not None
            if confirmed:
                self.state["active_project_slot"] = proj_slot
            return self.readback_project(expected_pack=pack_id, expected_slot=proj_slot, expected_name="Buddy Backbeat")
        except PermissionError as exc:
            self.state.update(status="Blocked", detail=str(exc))
            return self.snapshot()
        except (RuntimeError, ValueError, OSError, TimeoutError) as exc:
            return self._failure(exc)

    def readback_project(self, expected_pack=None, expected_slot=None, expected_name=None):
        if not self.state["session_open"]:
            raise RuntimeError("Open a paired Packs session before reading the active project")
        blocked = self._ensure_stopped()
        if blocked:
            return blocked
        try:
            settings = self._query_settings()
            pack_id = settings["active_pack"]
            if pack_id >= 32:
                self.state.update(status="Blocked", detail="The Rhythm guest did not report a valid active pack.")
                return self.snapshot()
            slot = expected_slot if expected_slot is not None else self.state.get("active_project_slot")
            if slot is None:
                projects = self._read_directory(pack=pack_id, file_type=3)
                if not projects:
                    self.state.update(status="Blocked", detail=f"Pack {pack_id + 1} has no saved projects.")
                    return self.snapshot()
                slot = projects[0]["slot"]
            image = self._read_project_bytes(pack_id, slot)
            if len(image) != PROJECT_SIZE or image[:4] != b"RUSE":
                self.state.update(status="Blocked", detail="Readback did not return a valid Circuit Rhythm project.")
                return self.snapshot()
            name = image[16:48].split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()
            tracks = [image[0x28CEC + i] for i in range(8)]
            info = {
                "pack": pack_id,
                "slot": slot,
                "name": name,
                "size": len(image),
                "sha256": hashlib.sha256(image).hexdigest(),
                "tracks": tracks,
                "channels": settings["channels"],
            }
            self.state.update(active_slot=pack_id, active_project_slot=slot, active_project=info)
            if expected_pack is not None and pack_id != expected_pack:
                self.state.update(status="Blocked", detail=f"Active pack is {pack_id + 1}, expected {expected_pack + 1}.")
                return self.snapshot()
            if expected_name and expected_name.lower() not in name.lower():
                self.state.update(status="Blocked", detail=f"Active project is '{name}', expected '{expected_name}'.")
                return self.snapshot()
            self.state.update(
                status="Passed",
                detail=f"Read back active project '{name}' (Pack {pack_id + 1}, Slot {slot + 1}, {len(image)} bytes).",
            )
            return self.snapshot()
        except PermissionError as exc:
            self.state.update(status="Blocked", detail=str(exc))
            return self.snapshot()
        except (RuntimeError, ValueError, OSError, TimeoutError) as exc:
            return self._failure(exc)

    def verify_playback(self, passes=2):
        if not self.state["session_open"]:
            raise RuntimeError("Open a paired Packs session before verifying playback")
        blocked = self._ensure_stopped()
        if blocked:
            return blocked
        clocks_per_pass = []
        events_per_pass = []
        passed_passes = 0
        try:
            for _ in range(passes):
                play_state = self.transport("play")
                if play_state.get("transport_state") != "Playing":
                    break
                msgs = self._observe_packets(self.guest.tick(250))
                clocks = sum(1 for m in msgs if m == [248])
                events = sum(1 for m in msgs if 0x80 <= m[0] <= 0xEF and m[0] != 0xCF)
                clocks_per_pass.append(clocks)
                events_per_pass.append(events)
                stop_state = self.transport("stop")
                if stop_state.get("transport_state") != "Stopped":
                    break
                passed_passes += 1
            repeatable = passed_passes == passes
            playback = {
                "passes": passes,
                "passed_passes": passed_passes,
                "clocks_per_pass": clocks_per_pass,
                "events_per_pass": events_per_pass,
                "repeatable": repeatable,
            }
            self.state["playback"] = playback
            if repeatable:
                self.state.update(
                    status="Passed",
                    detail=f"Verified repeatable playback across {passed_passes}/{passes} play/stop passes.",
                )
            else:
                self.state.update(
                    status="Blocked",
                    detail=f"Playback only completed {passed_passes}/{passes} play/stop passes.",
                )
            return self.snapshot()
        except (RuntimeError, ValueError, OSError, TimeoutError) as exc:
            return self._failure(exc)
