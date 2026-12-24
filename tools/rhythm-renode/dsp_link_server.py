# SPDX-License-Identifier: MPL-2.0
"""Reference server for RhythmDspLink.cs's wire format (docs/RHYTHM_DSP_LINK.md, roadmap step 5).

The real server is the DSP harness (`rhythm-dsp --serve PORT`). This one stands in for it in tests: it keeps
every event it gets and answers each SPI byte with a function of it, so a test can check that bytes, pin changes
and times cross the link in order and that replies come back.

Client to server, little endian: a type byte, the virtual time in ns (u64), then
  'H' u32 version  -> server answers u32 version
  'P' u8 pin, u8 level
  'B' u8 byte      -> server answers u8 byte, u8 flags (bit 0: the ready pin's level)
  'T'              a time tick while SPI2 may be quiet; no answer
"""
import socket
import struct
import threading

VERSION = 1


def _read(conn, n):
    data = b""
    while len(data) < n:
        chunk = conn.recv(n - len(data))
        if not chunk:
            raise EOFError
        data += chunk
    return data


class LinkServer:
    """Serves one client on a background thread. answer(byte, pins) -> (reply, ready level)."""

    def __init__(self, answer=None, port=0):
        self.answer = answer or (lambda b, pins: (b ^ 0xFF, not pins.get(1, True)))
        self.events = []            # (type, time_ns, values...)
        self.pins = {}
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", port))
        self.sock.listen(1)
        self.port = self.sock.getsockname()[1]
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        conn, _ = self.sock.accept()
        conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        try:
            while True:
                kind, t = struct.unpack("<cQ", _read(conn, 9))
                if kind == b"H":
                    (version,) = struct.unpack("<I", _read(conn, 4))
                    self.events.append(("H", t, version))
                    conn.sendall(struct.pack("<I", VERSION))
                elif kind == b"P":
                    pin, level = _read(conn, 2)
                    self.pins[pin] = bool(level)
                    self.events.append(("P", t, pin, level))
                elif kind == b"B":
                    (byte,) = _read(conn, 1)
                    reply, ready = self.answer(byte, self.pins)
                    self.events.append(("B", t, byte, reply))
                    conn.sendall(bytes([reply & 0xFF, 1 if ready else 0]))
                elif kind == b"T":
                    self.events.append(("T", t))
                else:
                    raise ValueError("unknown message %r" % kind)
        except EOFError:
            pass
        finally:
            conn.close()
            self.sock.close()
