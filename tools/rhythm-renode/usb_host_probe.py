"""Renode 1.17.1 IronPython host for the emulated Rhythm. Run with the CPU paused.

    python "execfile('/absolute/path/usb_host_probe.py')"
    python "probe = RhythmUsbProbe(self.Machine)"
    emulation RunFor "1.5"
    python "probe.run('/absolute/path/version-capture.json')"

Attach before boot. run() advances only simulated time and records both USB
directions, raw control and MIDI packets, including a partial trace on timeout.
The sole application message is the read-only version query; validate a complete
capture independently with version_proof.py. No physical USB ports are opened.
"""
import binascii
import json


def hex_data(data):
    return binascii.hexlify(bytearray(data)).decode("ascii")


def midi_endpoints(config):
    """Select cable zero on MIDIStreaming alternate setting zero, never storage."""
    if len(config) < 9 or config[1] != 2 or config[0] != 9:
        raise ValueError("invalid USB configuration header")
    total = config[2] | (config[3] << 8)
    if total != len(config):
        raise ValueError("truncated USB configuration")
    offset = 0
    candidates = []
    ports = None
    while offset < total:
        if offset + 2 > total:
            raise ValueError("incomplete USB descriptor")
        size, kind = config[offset:offset + 2]
        if size < 2 or offset + size > total:
            raise ValueError("invalid USB descriptor length")
        desc = config[offset:offset + size]
        if kind == 4:
            if size < 9:
                raise ValueError("short USB interface descriptor")
            ports = None
            if desc[3] == 0 and desc[5:7] == [1, 3]:
                ports = {}
                candidates.append(ports)
        elif kind == 5 and ports is not None:
            if size < 7:
                raise ValueError("short USB endpoint descriptor")
            if (desc[3] & 3) == 2:
                address = desc[2]
                direction = address >> 7
                if direction in ports or not address & 15 or address & 0x70:
                    raise ValueError("ambiguous or invalid MIDI bulk endpoint")
                ports[direction] = address
        offset += size
    pairs = [p for p in candidates if 0 in p and 1 in p]
    if len(pairs) != 1 or not config[5]:
        raise ValueError("expected one MIDIStreaming interface with a bulk pair")
    return config[5], pairs[0][0], pairs[0][1]


class CableZeroSysex(object):
    def __init__(self):
        self.partial = []

    def feed(self, data):
        if len(data) % 4:
            raise ValueError("incomplete USB-MIDI event packet")
        messages = []
        for pos in range(0, len(data), 4):
            header = data[pos]
            if header >> 4:
                continue
            cin = header & 15
            if cin not in (4, 5, 6, 7):
                if cin != 15 and self.partial:
                    raise ValueError("incomplete SysEx interrupted by another MIDI message")
                continue
            count = 3 if cin == 4 else cin - 4
            body = data[pos + 1:pos + 1 + count]
            if cin == 5 and body == [0xF6] and not self.partial:
                continue
            final = cin != 4
            if not self.partial and body[0] != 0xF0:
                raise ValueError("SysEx fragment without start")
            if final and body[-1] != 0xF7:
                raise ValueError("SysEx fragment without end")
            content = body if not final else body[:-1]
            for i, byte in enumerate(content):
                if byte > 127 and not (i == 0 and not self.partial and byte == 0xF0):
                    raise ValueError("unexpected status byte in SysEx")
            self.partial.extend(body)
            if len(self.partial) > 65536:
                raise ValueError("oversized SysEx")
            if final:
                messages.append(self.partial)
                self.partial = []
        return messages


class RhythmUsbProbe(object):
    def __init__(self, machine):
        from Antmicro.Renode.Core import EmulationManager
        self.emulation = EmulationManager.Instance.CurrentEmulation
        self.machine = machine
        self.otg = machine['sysbus.rhythmOtg']
        self.connection = self.otg.ConnectUSB()
        self.ms = 0
        self.capture = {"frames": [], "usb": [], "status": "attached"}

    def tick(self, delay=5):
        from Antmicro.Renode.Time import TimeInterval
        self.emulation.RunFor(TimeInterval.FromMilliseconds(delay))
        self.ms += delay

    def reg(self, offset):
        return self.machine.SystemBus.ReadDoubleWord(0x40040000 + offset)

    def wait(self, predicate, label, budget=1000, interval=5):
        deadline = self.ms + budget
        while True:
            result = predicate()
            if result is not None:
                return result
            if self.ms >= deadline:
                raise ValueError("timeout waiting for " + label)
            self.tick(interval)

    def trace(self, direction, ep, kind, data):
        self.capture["usb"].append([direction, self.ms, ep, kind, hex_data(data)])

    def packet(self, pipe, ep):
        ready, data = pipe.TryRead()
        if ready:
            result = [int(b) for b in data]
            self.trace("<", ep, "DATA", result)
            return result
        return None

    def out(self, pipe, ep, data):
        from System import Array, Byte
        def writable():
            ctl = self.reg(0xB00 + 32 * ep)
            return True if ctl & (1 << 15) and ctl & (1 << 31) and not ctl & (1 << 17) else None
        self.wait(writable, "OUT endpoint " + str(ep))
        pipe.Write(Array[Byte](data))
        self.trace(">", ep, "DATA", data)

    def control(self, request, value, count=0):
        from Antmicro.Renode.Core.USB import Direction, SetupPacket
        from System import Byte, UInt16
        setup = SetupPacket()
        # IronPython uses a boxed CLR struct. Plain assignment modifies a copy.
        direction = Direction.DeviceToHost if count else Direction.HostToDevice
        SetupPacket.Direction.SetValue(setup, direction)
        SetupPacket.Request.SetValue(setup, Byte(request))
        SetupPacket.Value.SetValue(setup, UInt16(value))
        SetupPacket.Count.SetValue(setup, UInt16(count))
        self.ep0.SetupPacketWrite(setup)
        self.trace(">", 0, "SETUP", [128 if count else 0, request, value & 255, value >> 8,
                                     0, 0, count & 255, count >> 8])
        data = []
        while True:
            chunk = self.wait(lambda: self.packet(self.ep0, 0x80), "EP0 IN")
            data.extend(chunk)
            if len(data) > count:
                raise ValueError("oversized EP0 response")
            if len(data) == count or len(chunk) < self.max_control_packet:
                break
        if count:
            self.out(self.ep0, 0, [])
        self.tick()
        return data

    def exchange(self):
        self.wait(lambda: True if not self.reg(0x804) & 2 else None,
                  "guest USB attach (DCTL.SDIS=0)", budget=2000, interval=50)
        self.ep0 = self.connection.ConnectEndpointSetup(0)
        if self.ep0 is None:
            raise ValueError("EP0 unavailable")
        self.max_control_packet = 8
        header = self.control(6, 0x0100, 8)
        if len(header) != 8 or header[:2] != [18, 1] or header[7] not in (8, 16, 32, 64):
            raise ValueError("invalid USB device descriptor header")
        self.max_control_packet = header[7]
        self.control(5, 1)
        if self.otg.Address != 1:
            raise ValueError("guest did not accept SET_ADDRESS")
        device = self.control(6, 0x0100, 18)
        if len(device) != 18 or device[:8] != header or device[8:12] != [0x35,0x12,0x38,0x01]:
            raise ValueError("guest did not report Circuit Rhythm 1235:0138")
        prefix = self.control(6, 0x0200, 9)
        if len(prefix) != 9 or prefix[:2] != [9, 2]:
            raise ValueError("invalid USB configuration descriptor header")
        total = prefix[2] | (prefix[3] << 8)
        if total < len(prefix):
            raise ValueError("invalid USB configuration length")
        config = self.control(6, 0x0200, total)
        if config[:9] != prefix:
            raise ValueError("configuration descriptor changed")
        configuration, out_ep, in_ep = midi_endpoints(config)
        self.control(9, configuration)
        self.wait(lambda: True if self.reg(0x900 + 32 * (in_ep & 15)) & 0x8000 else None,
                  "configured MIDI IN endpoint")
        reader = self.connection.ConnectEndpointRead(in_ep & 15)
        writer = self.connection.ConnectEndpointWrite(out_ep)
        decoder = CableZeroSysex()
        def read_versions():
            chunk = self.packet(reader, in_ep)
            if chunk is None:
                return None
            found = None
            for message in decoder.feed(chunk):
                if message[:6] == [240, 0, 32, 41, 0, 112]:
                    self.capture["frames"].append(["<", self.ms, hex_data(message)])
                    found = message
            return found
        # Any preexisting version reply must remain visible even if another
        # valid one follows the query. Drain consecutive available IN packets.
        for unused in range(64):
            count = len(self.capture["usb"])
            read_versions()
            if len(self.capture["usb"]) == count:
                break
        else:
            raise ValueError("MIDI IN backlog before query")
        if decoder.partial:
            raise ValueError("unfinished MIDI SysEx before query")
        self.out(writer, out_ep, [4,240,0,32, 4,41,0,112, 5,247,0,0])
        self.capture["frames"].append([">", self.ms, "f00020290070f7"])
        self.wait(read_versions, "Rhythm version reply")
        self.capture["status"] = "reply captured"

    def run(self, path):
        try:
            self.exchange()
        except Exception as error:
            self.capture["status"] = str(error)
            raise
        finally:
            with open(path, "w") as output:
                json.dump(self.capture, output, indent=2)
