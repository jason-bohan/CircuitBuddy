package com.circuitbuddy.display;

import java.util.Arrays;

public final class LiveDisplaySmoke {
    private static void check(boolean condition, String detail) {
        if (!condition) throw new AssertionError(detail);
    }

    private static byte[] packet(int command, int... data) {
        byte[] bytes = new byte[6 + data.length];
        bytes[0] = (byte)0xF0;
        bytes[1] = 0x7D;
        bytes[2] = 'F';
        bytes[3] = 'S';
        bytes[4] = (byte)command;
        for (int i = 0; i < data.length; i++) bytes[i + 5] = (byte)data[i];
        bytes[bytes.length - 1] = (byte)0xF7;
        return bytes;
    }

    private static void liveDecoder() {
        check(Arrays.equals(NativeDisplay.displayRequest(), packet(2)), "only FS logical request bytes");
        try (NativeDisplay display = new NativeDisplay()) {
            final byte[] hello = packet(0x10, 1, 0);
            final byte[] page = packet(0x11, 11, 1, 1, 1, 0);
            final byte[] unknownPage = packet(0x11, 127, 1, 1, 2, 0);
            final byte[] formantPage = packet(0x11, 17, 0, 1, 3, 0);
            final byte[] buddyPlayPage = packet(0x11, 18, 0, 1, 4, 0);
            final byte[] pastLastPage = packet(0x11, 19, 0, 1, 5, 0);
            display.startLive();

            check(display.receiveLive(page) == 0, "a stale PAGE cannot start the live feed");
            check(display.receiveLive(Arrays.copyOfRange(hello, 0, 3)) == 0, "partial HELLO");
            check(display.receiveLive(new byte[]{(byte)0xF8}) == 0, "clock inside split HELLO");
            check(display.receiveLive(Arrays.copyOfRange(hello, 3, hello.length)) == 0, "no page yet");
            check(display.receiveLive(unknownPage) == 0, "unknown page cannot finish the first handshake");
            check(display.receiveLive(packet(0x11, 11, 9, 1, 1, 0)) == 0, "out-of-range track rejected");
            check(display.receiveLive(packet(0x11, 11)) == 0, "truncated PAGE rejected");
            check(display.receiveLive(Arrays.copyOfRange(page, 0, 5)) == 0, "partial PAGE");
            check(display.receiveLive(Arrays.copyOfRange(page, 5, page.length))
                    == (NativeDisplay.READY | NativeDisplay.UPDATED), "fresh complete PAGE makes display ready");

            DisplayView image = new DisplayView();
            display.draw(image, true);
            check(image.labels.contains("SONG") && image.primitives > 0, "native live scene, Song override");
            DisplayView lastPage = new DisplayView();
            display.draw(lastPage, false);
            check(lastPage.primitives > 0, "the last valid page has a scene to preserve");
            check(display.receiveLive(unknownPage) == NativeDisplay.READY,
                    "unknown page must not count as a decoded update");
            DisplayView unchanged = new DisplayView();
            display.draw(unchanged, false);
            check(unchanged.labels.equals(lastPage.labels) && unchanged.primitives == lastPage.primitives,
                    "unknown page must keep the last valid scene");
            check(display.receiveLive(new byte[]{(byte)0xF8, (byte)0x90, 50, 100}) == NativeDisplay.READY,
                    "regular MIDI does not renew logical feed");
            byte[] wrong = packet(0x15, 1, 2, 3, 4, 5);
            wrong[3] = 'X';
            check(display.receiveLive(wrong) == NativeDisplay.READY, "foreign SysEx ignored");
            byte[] longMessage = Arrays.copyOf(wrong, 100);
            longMessage[3] = 'S';
            longMessage[10] = 0;
            longMessage[99] = (byte)0xF7;
            check(display.receiveLive(longMessage) == NativeDisplay.READY, "oversized message discarded");
            check(display.receiveLive(packet(0x15, 1, 2, 3, 4, 5))
                    == (NativeDisplay.READY | NativeDisplay.UPDATED), "valid STATUS renews after malformed feed");

            check(display.receiveLive(packet(0x15, 46, 5, 0, 0, 0, 2, 39, 7, 0, 0, 3, 0))
                    == (NativeDisplay.READY | NativeDisplay.UPDATED), "extended STATUS arrives live");
            image = new DisplayView();
            display.draw(image, false);
            check(image.labels.contains("Rhythm WAV 935 ms · FM-1 misses +3"), "native footer renders actual timing");
            display.receiveLive(packet(0x15, 46, 5, 0, 0, 0));
            image = new DisplayView();
            display.draw(image, false);
            check(!image.labels.contains("Rhythm WAV 935 ms · FM-1 misses +3"), "legacy STATUS retires timing instead of showing stale evidence");

            check(display.receiveLive(hello) == 0, "a fresh handshake clears the old page");
            image = new DisplayView();
            display.draw(image, true);
            check(image.primitives == 0, "no stale scene after HELLO");
            check(display.receiveLive(packet(0x10, 2, 0)) == NativeDisplay.UNSUPPORTED,
                    "unsupported protocol version is visible to the connection UI");
            check(display.receiveLive(page) == NativeDisplay.UNSUPPORTED, "never repurpose unsupported session");
            check(display.receiveLive(hello) == NativeDisplay.UNSUPPORTED, "requires fresh session after rejection");

            display.startLive();
            check(display.receiveLive(hello) == 0, "reset clears unsupported session");
            check(display.receiveLive(unknownPage) == 0, "new session still waits for a known page");
            check(display.receiveLive(formantPage) == (NativeDisplay.READY | NativeDisplay.UPDATED),
                    "new connection accepts Formant");
            check(display.receiveLive(buddyPlayPage) == (NativeDisplay.READY | NativeDisplay.UPDATED),
                    "Buddy Play, the highest v1 page, keeps the feed live");
            check(display.receiveLive(pastLastPage) == NativeDisplay.READY, "a page past Buddy Play is unknown, not an update");
            check(!display.replay(new byte[0]), "switching to offline replay returns to the previous API");
            check(display.receiveLive(page) == 0, "live bytes cannot affect Replay");
        }
    }

    private static void timers() {
        DisplaySession session = new DisplaySession();
        final long first = session.begin(10);
        check(session.tick(11) == DisplaySession.Action.NONE, "no request during BLE open");
        check(session.tick(12_010) == DisplaySession.Action.OPEN_TIMEOUT, "BLE open timeout");
        session.stop(12_010);
        check(!session.owns(first) && !session.opened(first, 12_011), "late opened device belongs to old session");

        final long second = session.begin(12_012);
        check(session.opened(second, 12_100), "second open");
        check(session.tick(12_100) == DisplaySession.Action.REQUEST, "immediate initial request");
        check(session.tick(14_099) == DisplaySession.Action.NONE, "no request flood");
        check(session.tick(14_100) == DisplaySession.Action.REQUEST, "2 second cadence");
        check(session.tick(20_100) == DisplaySession.Action.HELLO_TIMEOUT, "no valid HELLO/PAGE");
        session.stop(20_100);
        check(!session.mayOpen(25_099), "old firmware subscription lease must expire");
        final long third = session.begin(25_100);
        check(session.opened(third, 25_102), "open after lease");
        check(session.tick(25_102) == DisplaySession.Action.REQUEST, "request on new connection");
        session.feed(second, 25_103, true, true);
        check(session.state() == DisplaySession.State.WAITING, "stale feed does not connect");
        session.feed(third, 25_104, true, true);
        check(session.state() == DisplaySession.State.LIVE, "validated page connects");
        session.feed(third, 26_104, true, true); // real decoded STATUS
        session.feed(third, 32_000, true, false); // invalid packet
        check(session.tick(33_104) == DisplaySession.Action.FEED_LOST, "bad input doesn't keep a stale scene alive");
        session.feed(third, 33_105, true, true);
        check(session.tick(33_105) == DisplaySession.Action.FEED_LOST, "late feed does not revive expired deadline");
        session.stop(33_106);
        check(session.tick(100_000) == DisplaySession.Action.NONE, "no background keepalive");
    }

    private static void inboxUnderPlayback() {
        final byte[] hello = packet(0x10, 1, 0);
        final byte[] page = packet(0x11, 17, 1, 1, 1, 0);
        final byte[] clock = {(byte)0xF8};
        final byte[] music = {(byte)0x90, 60, 96, (byte)0xB0, 20, 64, (byte)0xF8};
        DisplayInbox inbox = new DisplayInbox();
        check(inbox.offer(hello, 0, 3), "first display fragment schedules a drain");
        for (int i = 0; i < DisplayInbox.MAX_PENDING * 3; i++) inbox.offer(clock, 0, clock.length);
        inbox.offer(hello, 3, hello.length - 3);
        for (int i = 0; i < DisplayInbox.MAX_PENDING * 3; i++) inbox.offer(music, 0, music.length);
        byte[] mixed = Arrays.copyOf(music, music.length + page.length);
        System.arraycopy(page, 0, mixed, music.length, page.length);
        inbox.offer(mixed, 0, mixed.length);
        DisplayInbox.Batch batch = inbox.drain();
        check(!batch.overflow && batch.data.size() == 3, "music does not fill the display queue");
        try (NativeDisplay display = new NativeDisplay()) {
            display.startLive();
            check(display.receiveLive(batch.data.get(0)) == 0, "first HELLO fragment preserved");
            check(display.receiveLive(batch.data.get(1)) == 0, "HELLO completes despite clock burst");
            check(display.receiveLive(batch.data.get(2)) == (NativeDisplay.READY | NativeDisplay.UPDATED),
                    "FM-1 page arrives through mixed MIDI");
            check(!inbox.offer(music, 0, music.length) && inbox.drain().data.isEmpty(),
                    "ordinary playback neither schedules a drain nor renews the display");
            display.startLive();
            inbox.offer(hello, 0, 3);
            inbox.offer(music, 0, music.length); // channel status interrupts a partial SysEx
            inbox.offer(hello, 3, hello.length - 3);
            inbox.offer(page, 0, page.length);
            int flags = 0;
            for (byte[] part : inbox.drain().data) flags = display.receiveLive(part);
            check(flags == 0, "the tail of an interrupted HELLO cannot falsely mark the feed live");
        }
    }

    private static void inbox() {
        DisplayInbox inbox = new DisplayInbox();
        byte[] binderBuffer = {1, (byte)0xF0, 0x7D, (byte)'F'};
        check(inbox.offer(binderBuffer, 1, 2), "first chunk posts the drain");
        binderBuffer[1] = 9;
        check(!inbox.offer(binderBuffer, 3, 1), "queued chunk doesn't post a second task");
        DisplayInbox.Batch batch = inbox.drain();
        check(!batch.overflow && batch.data.size() == 2, "one ordered batch");
        check(Arrays.equals(batch.data.get(0), new byte[]{(byte)0xF0, 0x7D}), "copies offset and count before binder buffer reuse");
        check(Arrays.equals(batch.data.get(1), new byte[]{(byte)'F'}), "next fragment ordering");
        check(inbox.offer(binderBuffer, 0, 1), "next fragment survives a drain boundary");
        final byte[] status = packet(0x15, 1, 2, 3, 4, 5);
        for (int i = 1; i <= DisplayInbox.MAX_PENDING; ++i) {
            check(!inbox.offer(status, 0, status.length), "one task even on display overflow");
        }
        batch = inbox.drain();
        check(batch.overflow && batch.data.isEmpty(), "overflow discards queued stream and requests reset");
        check(!inbox.offer(binderBuffer, 0, 1), "overflow never resumes the partial stream");
        inbox.close();
        check(!inbox.offer(binderBuffer, 0, 1), "closed receiver cannot retain late data");
        DisplayInbox fresh = new DisplayInbox();
        byte[] oversized = new byte[1025];
        oversized[0] = (byte)0xF0;
        check(fresh.offer(oversized, 0, oversized.length) && fresh.drain().overflow,
                "oversized SysEx callback aborts");
    }

    public static void main(String[] args) {
        liveDecoder();
        timers();
        inboxUnderPlayback();
        inbox();
        System.out.println("Android live display framing, sender, deadlines, and reconnect passed");
    }
}
