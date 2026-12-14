package com.circuitbuddy.display;

/** UI-thread owner of the shared C decoder. The Canvas adapter is valid only during draw. */
final class NativeDisplay implements AutoCloseable {
    static { System.loadLibrary("circuitbuddy_display"); }

    static final int READY = 1, UPDATED = 2, UNSUPPORTED = 4;

    private long handle = create();
    NativeDisplay() {
        if (handle == 0) throw new OutOfMemoryError("FM-1 logical state");
    }

    boolean replay(byte[] bytes) { return replay(handle, bytes); }
    void startLive() { startLive(handle); }
    int receiveLive(byte[] bytes) { return receiveLive(handle, bytes); }
    static native byte[] displayRequest();
    void draw(DisplayView surface, boolean song) { draw(handle, surface, song); }

    @Override public void close() {
        if (handle != 0) {
            destroy(handle);
            handle = 0;
        }
    }

    private static native long create();
    private static native void destroy(long handle);
    private static native boolean replay(long handle, byte[] bytes);
    private static native void startLive(long handle);
    private static native int receiveLive(long handle, byte[] bytes);
    private static native void draw(long handle, DisplayView surface, boolean song);
}
