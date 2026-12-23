// Arrhythmia firmware (ARP), 9f4a5e2dc9cecdfb4a3be2c62d5dc48e77632d30.
// docs/dev/devkit-sysex.md; patches/src/{arp,trackmodes,devkit_abi3}.c
const ARP_PREFIX = [0xf0, 0, 0x20, 0x29, 0, 0x60, 0x11];
const ARP_FIELDS = ['flags', 'mode', 'rate', 'octaves', 'gate'];
const ARP_LIMITS = [3, 4, 5, 2, 3];
const ARP_STATUS = ['REFUSED', 'OK', 'BUSY', 'READONLY'];
const ARP_BLOCK = ['OK', 'EMPTY', 'NOSTORE', 'BADMAGIC', 'BADVERSION',
    'BADFLAGS', 'BADLENGTH', 'BADCRC'];
const ARP_RECORD = ['UNSET', 'VALID', 'INVALID_OR_NOT_WRITABLE'];
const byteUpTo = (value, max) => Number.isInteger(value) && value >= 0 && value <= max;

export function encodeArpStatus() {
    return Uint8Array.of(...ARP_PREFIX, 0, 0xf7);
}

export function encodeArpSet(config) {
    const values = ARP_FIELDS.map(field => config?.[field]);
    if (!values.every((value, i) => byteUpTo(value, ARP_LIMITS[i]))) {
        throw new RangeError('Track 8 ARP requires all five in-range fields');
    }
    return Uint8Array.of(...ARP_PREFIX, 1, ...values, 0xf7);
}

export function decodeArpReply(frame, expectedSub) {
    if (!(Array.isArray(frame) || frame instanceof Uint8Array) || frame.length !== 21 ||
        frame[20] !== 0xf7 || !ARP_PREFIX.every((value, i) => frame[i] === value)) return null;
    for (let i = 7; i < 20; i++) if (!byteUpTo(frame[i], 127)) return null;
    if (!byteUpTo(frame[7], 1) || (expectedSub !== undefined && frame[7] !== expectedSub) ||
        frame[8] >= ARP_STATUS.length || frame[9] >= ARP_BLOCK.length || frame[10] >= ARP_RECORD.length ||
        !ARP_LIMITS.every((max, i) => byteUpTo(frame[11 + i], max))) return null;

    return {
        sub: frame[7],
        status: ARP_STATUS[frame[8]],
        block: ARP_BLOCK[frame[9]],
        record: ARP_RECORD[frame[10]],
        config: Object.fromEntries(ARP_FIELDS.map((field, i) => [field, frame[11 + i]])),
        held: frame[16],
        // put7 stores high septet first. "notTaken" saturates; steps wraps at 14 bits.
        played: frame[17] * 128 + frame[18],
        notTaken: frame[19],
    };
}

// send must hand off bytes synchronously to the caller-owned transport; it must not queue offline.
// accept receives a connection identity from that transport, never from the frame.
// Only call this after confirming the loaded engine and the active native project.
// Command 11 replies have no request ID or project token; a late same-sub reply
// can look valid. Own this command on the connection and drain retired delivery.
// After timeout or abandoning a pending request, wait for a genuine reconnect.
export function createArpSession({ send, setTimer = setTimeout, clearTimer = clearTimeout, now = Date.now, timeoutMs = 750, freshStatusMs = 2000 }) {
    const seenPorts = new WeakSet();
    let port = null, context = null, pending = null, snapshot = null, quarantined = false;
    function finish(result) {
        const work = pending;
        pending = null;
        if (!work) return;
        clearTimer(work.timer);
        work.resolve(result);
    }
    function lost(result) {
        snapshot = null;
        if (!pending) return;
        quarantined = true;
        finish({ kind: result });
    }
    return {
        // Identifiers must be unique per real connection. Ignore fake reconnect on the same session.
        reconnect(nextPort) {
            if (!nextPort || typeof nextPort !== 'object' || seenPorts.has(nextPort)) return false;
            seenPorts.add(nextPort);
            finish({ kind: 'disconnected' });
            port = nextPort;
            context = snapshot = null;
            quarantined = false;
            return true;
        },
        disconnect(connection) {
            if (connection !== port) return;
            lost('disconnected');
            context = snapshot = null;
            quarantined = true;
        },
        // The bridge must clear/change the opaque token on project, engine, pack or route changes.
        // Passing null means native context is unverified. This never sends a request.
        setContext(connection, nextContext) {
            if (connection !== port || !port || nextContext === context) return;
            lost('context-lost');
            context = nextContext || null;
            snapshot = null;
        },
        request(connection, token, operation, config) {
            if (!port || connection !== port || !context || token !== context) {
                return Promise.resolve({ kind: 'context-lost' });
            }
            if (quarantined) return Promise.resolve({ kind: 'quarantined' });
            if (pending) return Promise.resolve({ kind: 'in-flight' });
            let sub, packet;
            if (operation === 'status') {
                sub = 0;
                packet = encodeArpStatus();
            } else if (operation === 'set') {
                sub = 1;
                if (snapshot === null || now() - snapshot.at > freshStatusMs) {
                    return Promise.resolve({ kind: 'fresh-status-required' });
                }
                if (!snapshot.writable) {
                    return Promise.resolve({ kind: 'not-writable' });
                }
                try { packet = encodeArpSet(config); } catch { return Promise.resolve({ kind: 'invalid-settings' }); }
            } else {
                return Promise.resolve({ kind: 'invalid-operation' });
            }
            snapshot = null;
            return new Promise(resolve => {
                const work = { port, token, sub, resolve, timer: null };
                pending = work;
                work.timer = setTimer(() => {
                    if (pending === work) lost('timeout');
                }, timeoutMs);
                try {
                    send(connection, packet);
                } catch {
                    if (pending === work) lost('send-failed');
                }
            });
        },
        accept(connection, token, frame) {
            const work = pending;
            if (!work || work.port !== connection || work.token !== token ||
                connection !== port || !context || token !== context || quarantined) return false;
            const reply = decodeArpReply(frame, work.sub);
            if (!reply) return false;
            if (work.sub === 0) {
                snapshot = { at: now(), writable: reply.status === 'OK' &&
                    ['OK', 'EMPTY'].includes(reply.block) && reply.record !== 'INVALID_OR_NOT_WRITABLE' };
            }
            finish({ kind: 'reply', reply });
            return true;
        }
    };
}

// BDY-02: Mixer + Note emits status 0xaf, control 92 (0x5c), value = 0-based slot.
// Accept only when the reply slot matches current focus and that slot is Bass.
export function shouldOpenNativeBassArp({ slot, focusedSlot, focusedEngine } = {}) {
    return Number.isInteger(slot) && slot >= 0 && slot < 8 &&
        slot === focusedSlot && focusedEngine === 'Bass';
}

export function acceptNativeBassArpChord(word, focus) {
    if (!Number.isInteger(word) || (word & 0xffff) !== 0x5caf) return false;
    return shouldOpenNativeBassArp({ slot: (word >>> 16) & 0x7f, ...focus });
}


