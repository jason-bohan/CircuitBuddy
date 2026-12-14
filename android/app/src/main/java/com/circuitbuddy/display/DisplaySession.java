package com.circuitbuddy.display;

/** One display subscriber. All calls use the same clock and owner thread. */
final class DisplaySession {
    enum State { IDLE, OPENING, WAITING, LIVE }
    enum Action { NONE, REQUEST, OPEN_TIMEOUT, HELLO_TIMEOUT, FEED_LOST }
    private static final long OPEN_MS = 12_000, HELLO_MS = 8_000, SILENT_MS = 7_000;
    private static final long KEEPALIVE_MS = 2_000, REOPEN_MS = 5_000;

    private State state = State.IDLE;
    private long generation;
    private long expiry;
    private long nextRequest;
    private long reopenAfter;
    private boolean sent;

    State state() { return state; }
    boolean owns(long token) { return state != State.IDLE && generation == token; }
    boolean mayOpen(long now) { return state == State.IDLE && now >= reopenAfter; }

    long begin(long now) {
        if (!mayOpen(now)) throw new IllegalStateException("Display is still closing");
        state = State.OPENING;
        expiry = now + OPEN_MS;
        sent = false;
        return ++generation;
    }

    boolean opened(long token, long now) {
        if (!owns(token) || state != State.OPENING || now >= expiry) return false;
        state = State.WAITING;
        expiry = now + HELLO_MS;
        nextRequest = now;
        return true;
    }

    boolean canAccept(long token, long now) {
        return owns(token) && state != State.OPENING && now < expiry;
    }

    void feed(long token, long now, boolean validPage, boolean decoded) {
        if (!canAccept(token, now)) return;
        if (!validPage && state == State.LIVE) {
            state = State.WAITING;
            expiry = now + HELLO_MS;
        } else if (validPage && decoded) {
            state = State.LIVE;
            expiry = now + SILENT_MS;
        }
    }

    Action tick(long now) {
        if (state == State.IDLE) return Action.NONE;
        if (now >= expiry) {
            if (state == State.OPENING) return Action.OPEN_TIMEOUT;
            if (state == State.WAITING) return Action.HELLO_TIMEOUT;
            return Action.FEED_LOST;
        }
        if (state != State.OPENING && now >= nextRequest) {
            nextRequest = now + KEEPALIVE_MS;
            sent = true;
            return Action.REQUEST;
        }
        return Action.NONE;
    }

    void stop(long now) {
        if (state != State.IDLE) {
            if (sent) reopenAfter = now + REOPEN_MS;
            sent = false;
            state = State.IDLE;
            generation++;
        }
    }
}
