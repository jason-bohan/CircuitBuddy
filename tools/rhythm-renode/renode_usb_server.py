"""Renode 1.17.1 IronPython TCP/JSON-lines USB-MIDI bridge server for Rhythm 7474.

Run inside Renode after loading the machine and before booting (or after attach):
    python "execfile('/c/repos/cb-modules-offline/tools/rhythm-renode/renode_usb_server.py')"
    python "serve_usb_bridge(self.Machine, port_file='/tmp/cb-renode-port.txt')"
"""
import binascii
import json
import socket

from usb_host_probe import RhythmUsbProbe, hex_data


class LiveRhythmUsbServer(RhythmUsbProbe):
    def __init__(self, machine):
        super(LiveRhythmUsbServer, self).__init__(machine)
        self.reader = None
        self.writer = None
        self.out_ep = None
        self.in_ep = None

    def enumerate_midi(self):
        self.wait(lambda: True if not self.reg(0x804) & 2 else None,
                  "guest USB attach (DCTL.SDIS=0)", budget=5000, interval=25)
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
        if len(device) != 18 or device[:8] != header or device[8:12] != [0x35, 0x12, 0x38, 0x01]:
            raise ValueError("guest did not report Circuit Rhythm 1235:0138")
        prefix = self.control(6, 0x0200, 9)
        total = prefix[2] | (prefix[3] << 8)
        config = self.control(6, 0x0200, total)
        from usb_host_probe import midi_endpoints
        configuration, out_ep, in_ep = midi_endpoints(config)
        self.control(9, configuration)
        self.wait(lambda: True if self.reg(0x900 + 32 * (in_ep & 15)) & 0x8000 else None,
                  "configured MIDI IN endpoint")
        self.out_ep = out_ep
        self.in_ep = in_ep
        self.reader = self.connection.ConnectEndpointRead(in_ep & 15)
        self.writer = self.connection.ConnectEndpointWrite(out_ep)
        return {
            "vid": "1235",
            "pid": "0138",
            "configuration": configuration,
            "out_ep": out_ep,
            "in_ep": in_ep,
        }

    def drain_in(self, max_packets=256):
        packets = []
        for _ in range(max_packets):
            chunk = self.packet(self.reader, self.in_ep)
            if chunk is None:
                break
            # Split multi-packet bulk transfers into 4-byte USB-MIDI event packets
            for pos in range(0, len(chunk) - (len(chunk) % 4), 4):
                pkt = chunk[pos:pos + 4]
                if pkt[0] != 0:
                    packets.append(hex_data(pkt))
        return packets

    def send_midi_packets(self, hex_packets, tick_ms=20, step_ms=5):
        for hp in hex_packets:
            raw = [ord(b) if isinstance(b, str) else b for b in binascii.unhexlify(hp)]
            if len(raw) != 4:
                raise ValueError("expected 4-byte USB-MIDI packet, got " + str(len(raw)))
            self.out(self.writer, self.out_ep, raw)
        return self.pump(tick_ms, step_ms)

    def button_trace(self, cpu):
        """Opt-in passive 7474 observer. Drain events between panel requests."""
        if not hasattr(self, "buttons"):
            self.buttons = []

            def observe(core, pc):
                # Pinned Arrhythmia tools/build_lightshow.py BW_SITES and STOCK_BW.
                # hook_button(ctx, code, down, d) may consume an edge before stock.
                if len(self.buttons) < 64:
                    self.buttons.append([self.ms, int(pc), int(core.GetRegisterUnsafe(1).RawValue),
                                         int(core.GetRegisterUnsafe(2).RawValue)])

            cpu.AddHook(0x080295D8, observe)
            cpu.AddHook(0x0804012A, observe)
        result, self.buttons = self.buttons, []
        return {"ok": True, "ms": self.ms, "buttons": result}

    def usb_trace(self, since=None):
        """Read raw transfers since a previous cursor, draining IN without ticking.

        No cursor starts a new observation at the current position. Keep
        already queued events in this initial drain, before any panel action.
        """
        rows = self.capture["usb"]
        start = len(rows) if since is None else int(since)
        if not 0 <= start <= len(rows):
            raise ValueError("invalid USB trace cursor")
        for _ in range(256):
            if self.packet(self.reader, self.in_ep) is None:
                return {"ok": True, "ms": self.ms, "cursor": len(rows), "usb": rows[start:]}
        raise ValueError("USB trace drain saturated; phase boundary uncertain")

    def pump(self, total_ms=20, step_ms=5):
        packets = self.drain_in()
        elapsed = 0
        while elapsed < total_ms:
            dt = min(step_ms, total_ms - elapsed)
            self.tick(dt)
            elapsed += dt
            packets.extend(self.drain_in())
        return packets


def serve_usb_bridge(machine, host="127.0.0.1", port=0, port_file=None, boot_ms=1000):
    server = LiveRhythmUsbServer(machine)
    if boot_ms > 0:
        server.tick(boot_ms)
    enum_info = server.enumerate_midi()
    # Drain any initial packets
    initial_packets = server.pump(20, 5)

    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((host, port))
    srv.listen(1)
    bound_port = srv.getsockname()[1]

    if port_file:
        with open(port_file, "w") as f:
            f.write(json.dumps({
                "port": bound_port,
                "ms": server.ms,
                "enum": enum_info,
                "initial_packets": initial_packets,
            }))
    print("LIVE_USB_BRIDGE_READY port=%d ms=%d" % (bound_port, server.ms))

    try:
        while True:
            conn, _ = srv.accept()
            buf = ""
            try:
                while True:
                    data = conn.recv(4096)
                    if not data:
                        break
                    if not isinstance(data, str):
                        data = data.decode("utf-8")
                    buf += data
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        line = line.strip()
                        if not line:
                            continue
                        req = json.loads(line)
                        cmd = req.get("cmd")
                        try:
                            if cmd == "ping":
                                resp = {"ok": True, "ms": server.ms, "enum": enum_info}
                            elif cmd == "button_trace_7474":
                                resp = server.button_trace(machine["sysbus.cpu"])
                            elif cmd == "usb_trace":
                                resp = server.usb_trace(req.get("since"))
                            elif cmd == "tick":
                                ms = int(req.get("ms", 20))
                                step_ms = int(req.get("step_ms", 5))
                                pkts = server.pump(ms, step_ms)
                                resp = {"ok": True, "ms": server.ms, "in_packets": pkts}
                            elif cmd == "send_usb_midi":
                                pkts_hex = req.get("packets", [])
                                tick_ms = int(req.get("tick_ms", 50))
                                step_ms = int(req.get("step_ms", 5))
                                in_pkts = server.send_midi_packets(pkts_hex, tick_ms, step_ms)
                                resp = {"ok": True, "ms": server.ms, "in_packets": in_pkts}
                            elif cmd == "save_fixture_state":
                                from native_save_fixture import project_state
                                resp = project_state(machine, req.get("scratch_bytes", False))
                            elif cmd == "save_fixture_step6":
                                adc = machine["sysbus.panelAdc"]
                                adc.SetPad(5, 4095)
                                try:
                                    server.pump(240, 10)
                                finally:
                                    adc.SetPad(5, -1)
                                server.pump(240, 10)
                                resp = {"ok": True, "ms": server.ms}
                            elif cmd == "panel_play":
                                # The panel-enabled stage supplies this switch at SPI4.
                                keys = machine["sysbus.spi4.panelKeys"]
                                keys.PlayPressed = True
                                try:
                                    in_pkts = server.pump(230, 10)
                                finally:
                                    keys.PlayPressed = False
                                in_pkts.extend(server.pump(230, 10))
                                resp = {"ok": True, "ms": server.ms, "in_packets": in_pkts}
                            elif cmd == "panel_press":
                                # Hold any set of panel switches ([[scan position, bit], ...]) for hold_ms, then
                                # release them and run after_ms more. RhythmPanelKeys.cs gives the positions.
                                keys = machine["sysbus.spi4.panelKeys"]
                                held = [(int(k[0]), int(k[1])) for k in req.get("keys", [])]
                                for position, bit in held:
                                    keys.Press(position, bit)
                                try:
                                    in_pkts = server.pump(int(req.get("hold_ms", 230)), 10)
                                finally:
                                    for position, bit in held:
                                        keys.Release(position, bit)
                                in_pkts.extend(server.pump(int(req.get("after_ms", 230)), 10))
                                resp = {"ok": True, "ms": server.ms, "in_packets": in_pkts,
                                        "scan_out": keys.LastScan}
                            elif cmd == "status":
                                pc = int(machine.SystemBus.ReadDoubleWord(0xE000EDF0))  # just status
                                resp = {
                                    "ok": True,
                                    "ms": server.ms,
                                    "enum": enum_info,
                                    "usb_trace_len": len(server.capture["usb"]),
                                }
                            elif cmd == "quit":
                                resp = {"ok": True, "ms": server.ms}
                                conn.sendall((json.dumps(resp) + "\n").encode("utf-8"))
                                return
                            else:
                                resp = {"ok": False, "error": "unknown cmd: " + str(cmd)}
                        except Exception as exc:
                            resp = {"ok": False, "error": str(exc), "ms": server.ms}
                        conn.sendall((json.dumps(resp) + "\n").encode("utf-8"))
            finally:
                conn.close()
    finally:
        srv.close()
