import {CB_SYSEX_HEADER, cbSysex} from "./sysex.js";
// Optional native Track 2 session, firmware/track-two-bass.h. No default probe,
// assignment, persistence or fallback to legacy WTS. The v1 probe has no nonce.
const header = [...CB_SYSEX_HEADER, 111];
const packet = (...bytes) => cbSysex(111, ...bytes);
const supported = packet(0, 1, 1, 4);
const timeout = 750;
// Correlation only, not authentication. Do not reuse an ID across bridge
// connections in a page, or normally across a reload.
let statusSerial;
export function trackTwoToken() {
    statusSerial ??= globalThis.crypto.getRandomValues(new Uint32Array(1))[0];
    statusSerial = ((statusSerial + 1) & 0x0fffffff) || 1;
    return [0,7,14,21].map(shift => (statusSerial >>> shift) & 127);
}
const value = (x, lo, hi) => Number.isInteger(x) && x >= lo && x <= hi;

export function trackTwoBassRoute({ send, online, canClear = online, project, clock = () => performance.now() }) {
    let phase = "idle", deadline = 0, armed = null, epoch = Symbol(), check = null, probeWait = null;
    let capture=null;
    function settleCapture(s,ok,unsubscribe=false) {
        if(capture!==s)return;
        capture=null;
        clearTimeout(s.timer);
        if(unsubscribe && online() && project()===s.binding){
            try{send(packet(9,1,4,...s.tag,0));}catch{}
        }
        s.start(null);
        s.end(ok);
    }
    function captureRequest(s,command,...tail) {
        clearTimeout(s.timer);
        s.timer=setTimeout(()=>settleCapture(s,false,true),timeout);
        try{send(packet(command,1,4,...s.tag,...tail));}
        catch{settleCapture(s,false,true);}
    }
    function captureKeys(onEdge) {
        refresh();
        if(typeof onEdge!=="function" || phase!=="ready" || !armed || capture)return Promise.resolve(null);
        return new Promise(start=>{
            let end;
            const done=new Promise(resolve=>{end=resolve;});
            const s=capture={binding:armed,tag:trackTwoToken(),onEdge,start,end,done,
                stage:"starting",count:0,held:new Map()};
            captureRequest(s,9,1);
        });
    }
    function receiveCapture(data) {
        const s=capture,command=data?.[5];
        if(!s || ![9,10,11].includes(command) ||
           !header.every((v,i)=>data[i]===v) || data[6]!==1 || data[7]!==1 || data[8]!==4 ||
           !s.tag.every((v,i)=>data[i+9]===v) || data.at(-1)!==247)return false;
        const a=data[13],b=data[14],c=data[15],d=data[16];
        if(command===9 && data.length===15 && value(a,0,1)){
            if(a===0)settleCapture(s,false);
            else if(s.stage==="starting"){
                clearTimeout(s.timer);
                s.stage="active";
                // Provisional edges only, until the native lane seals the exact count.
                // An abandoned capture cannot monopolize the lane indefinitely.
                s.timer=setTimeout(()=>settleCapture(s,false,true),60000);
                s.start(Object.freeze({
                    done:s.done,
                    finish(){
                        if(capture===s && s.stage==="active"){
                            s.stage="finishing";
                            captureRequest(s,11);
                        }
                        return s.done;
                    },
                    cancel:()=>settleCapture(s,false,true),
                }));
            }
        }else if(command===11 && data.length===17 && value(a,0,1) && value(b,0,127) && value(c,0,127)){
            if(s.stage==="finishing")settleCapture(s,a===1 && (b+(c<<7))===s.count);
        }else if(command===10 && data.length===18 && s.stage!=="starting" &&
                 a===(s.count&127) && s.count<4096 && value(b,0,26) && value(c,29,103) && value(d,0,127) &&
                 (d ? !s.held.has(b) : s.held.get(b)===c)){
            s.count++;
            if(d)s.held.set(b,c);else s.held.delete(b);
            try{s.onEdge({key:b,pitch:c,velocity:d,time:clock()});}
            catch{settleCapture(s,false,true);}
        }else settleCapture(s,false,true);
        return true;
    }
    function settleProbe(value) {
        if (!probeWait) return;
        const {timer, resolve} = probeWait;
        probeWait = null;
        clearTimeout(timer);
        resolve(value);
    }
    function settleStatus(result) {
        if (!check) return;
        const { timer, resolve } = check;
        check = null;
        clearTimeout(timer);
        resolve(result);
    }
    function retire(reassert = false) {
        epoch = Symbol(); // Even an unarmed reset invalidates a pending restore.
        settleStatus(null);
        if(capture)settleCapture(capture,false);
        if (!armed && !reassert) return;
        armed = null;
        if (canClear()) {
            try { send(packet(3, 1, 4)); } catch { phase = "closed"; }
        }
    }
    function close() {
        if (phase === "closed") return;
        phase = "closed";
        settleProbe(false);
        retire();
    }
    function refresh() {
        if (!online()) close();
        else {
            const binding = project();
            if (armed && armed !== binding) retire();
            if (check && (check.binding !== binding || clock() > check.deadline)) settleStatus(null);
        }
    }
    function sendRoute(message) {
        try { send(message); return true; }
        catch { close(); return false; }
    }
    function probe() {
        refresh();
        if (phase !== "idle") return false;
        phase = "pending";
        deadline = clock() + timeout;
        return sendRoute(packet(0));
    }
    function inspect(command) {
        refresh();
        const binding=project();
        if (phase === "closed" || !binding || (command === 8 && armed !== binding)) return Promise.resolve(null);
        if (check) return check.command === command ? check.promise : Promise.resolve(null);
        const tag=trackTwoToken();
        let resolve;
        const promise=new Promise(done => { resolve=done; });
        const expected=[...header,command,command === 4 ? 2 : 1,1,4,...tag];
        const timer=setTimeout(() => { if (check?.promise === promise) settleStatus(null); },timeout);
        check={command,promise,resolve,timer,expected,binding,deadline:clock()+timeout};
        try { send(packet(command,1,4,...tag)); }
        catch { settleStatus(null); } // A failed read must not change the assigned sound.
        return promise;
    }
    return {
        probe,
        waitForCapability() {
            refresh();
            if (phase === "ready" || phase === "closed") return Promise.resolve(phase === "ready");
            // The picker can retry a timed-out v1 read. Manual probe() stays one-shot.
            if (phase === "pending" && clock() >= deadline) {
                settleProbe(false);
                phase = "idle";
            }
            if (probeWait) return probeWait.promise;
            let resolve;
            const promise = new Promise(done => { resolve = done; });
            const timer = setTimeout(() => settleProbe(false), phase === "idle" ? timeout : deadline-clock());
            probeWait = {promise,resolve,timer};
            if (phase === "idle" && !probe()) settleProbe(false);
            return promise;
        },
        inspectNative: () => inspect(4),
        inspectPatch: () => inspect(8),
        captureKeys,
        receive(data) {
            refresh();
            if(receiveCapture(data))return true;
            if (check && data?.at(-1) === 247 && check.expected.every((byte,i) => data[i] === byte)) {
                const at=check.expected.length, flag=data[at], fields=data.length-at-2;
                if (check.command === 4 && fields === 0 && value(flag,0,1)) {
                    settleStatus({version:2,armed:flag === 1});
                    return true;
                }
                if (check.command === 8 && flag === 0 && fields === 0) {
                    settleStatus(null);
                    return true;
                }
                if (check.command === 8 && flag === 1 && fields === 10) {
                    const patch=Array.from(data.slice(at+1,-1));
                    if (!patch.every((byte,i) => value(byte,0,i === 2 ? 1 : i === 3 ? 3 : 127))) return false;
                    settleStatus(patch);
                    return true;
                }
            }
            if (phase !== "pending" || clock() > deadline ||
                data?.length !== supported.length || !supported.every((byte, i) => data[i] === byte)) return false;
            phase = "ready";
            settleProbe(true);
            return true;
        },
        ready() {
            refresh();
            return phase === "ready" && !!project();
        },
        reassertClear() {
            refresh();
            if (phase === "ready" && project())retire(true);
        },
        arm(patch) {
            refresh();
            const next = project();
            if (phase !== "ready" || !next || !Array.isArray(patch) || patch.length !== 10 ||
                !Array.from(patch).every((byte, i) => value(byte, 0, i === 2 ? 1 : i === 3 ? 3 : 127))) return false;
            // Track the possible arm before sending, so a thrown send can still attempt clear.
            settleStatus(null); // Only a read started after this arm can confirm it.
            armed = next;
            return sendRoute(packet(1, 1, 4, ...patch));
        },
        note(pitch, velocity) {
            refresh();
            return phase === "ready" && !!armed && value(pitch, 29, 103) && value(velocity, 0, 127) &&
                sendRoute(packet(2, 1, 4, pitch, velocity));
        },
        generation() { refresh(); return epoch; },
        clear: () => retire(),
        refresh,
        close,
    };
}
