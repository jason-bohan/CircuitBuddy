package com.circuitbuddy.display;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** Ordered binder-to-UI handoff, with at most one scheduled drain per batch. */
final class DisplayInbox {
    static final int MAX_PENDING = 32;
    private static final int MAX_BYTES = 1024;
    private List<byte[]> pending = new ArrayList<>();
    private boolean scheduled, overflow, closed;

    /** Called on Android MIDI callback threads. True means the caller must post a drain. */
    synchronized boolean offer(byte[] bytes, int offset, int count) {
        if (closed || overflow || count <= 0 || offset < 0 || count > bytes.length - offset) return false;
        if (count > MAX_BYTES || pending.size() == MAX_PENDING) {
            // Missing any fragment invalidates the stream until the connection is reset.
            pending.clear();
            overflow = true;
        } else {
            pending.add(Arrays.copyOfRange(bytes, offset, offset + count));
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
