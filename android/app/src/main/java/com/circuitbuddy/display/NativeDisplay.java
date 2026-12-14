package com.circuitbuddy.display;

/** UI-thread owner of the shared C decoder. The Canvas adapter is valid only during draw. */
final class NativeDisplay implements AutoCloseable {
    static { System.loadLibrary("circuitbuddy_display"); }

    private long handle = create();
    NativeDisplay() {
        if (handle == 0) throw new OutOfMemoryError("FM-1 logical state");
    }

    boolean replay(byte[] bytes) { return replay(handle, bytes); }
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
    private static native void draw(long handle, DisplayView surface, boolean song);
}
