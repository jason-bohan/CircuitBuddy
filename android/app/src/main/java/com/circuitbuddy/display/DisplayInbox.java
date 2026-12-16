package com.circuitbuddy.display;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** Ordered binder-to-UI handoff, with at most one scheduled drain per batch. */
final class DisplayInbox {
    static final int MAX_PENDING = 32;
    private static final int MAX_BYTES = 1024;
    private List<byte[]> pending = new ArrayList<>();
    private boolean scheduled, overflow, closed, inSysEx;

    /** Called on Android MIDI callback threads. True means the caller must post a drain. */
    synchronized boolean offer(byte[] bytes, int offset, int count) {
        if (closed || overflow || count <= 0 || offset < 0 || count > bytes.length - offset) return false;
        // Only SysEx can carry a display update. Real-time bytes may arrive
        // inside a split packet; other status bytes interrupt it and must reach
        // the decoder to discard its partial frame. Keep that framing across
        // callback and drain boundaries, but leave payload validation to JNI.
        byte[] display = null;
        int kept = 0;
        for (int i = offset; i < offset + count; i++) {
            int value = bytes[i] & 0xff;
            if (value >= 0xf8) continue;
            if (value == 0xf0) inSysEx = true;
            else if (!inSysEx) continue;
            else if (value >= 0x80) inSysEx = false;
            if (kept == MAX_BYTES || pending.size() == MAX_PENDING) {
                // Missing a candidate fragment invalidates the stream for this session.
                pending.clear();
                overflow = true;
                break;
            }
            if (display == null) display = new byte[Math.min(count, MAX_BYTES)];
            display[kept++] = bytes[i];
        }
        if (!overflow) {
            if (kept == 0) return false;
            pending.add(kept == display.length ? display : Arrays.copyOf(display, kept));
        }
        if (scheduled) return false;
        scheduled = true;
        return true;
    }

    synchronized Batch drain() {
        Batch result = new Batch(pending, overflow);
        pending = new ArrayList<>();
        scheduled = false;
        return result;
    }

    synchronized void close() {
        closed = true;
        inSysEx = false;
        pending.clear();
    }

    static final class Batch {
        final List<byte[]> data;
        final boolean overflow;

        Batch(List<byte[]> data, boolean overflow) {
            this.data = data;
            this.overflow = overflow;
        }
    }
}
