import assert from "node:assert/strict";
import { mock } from "node:test";
import * as kitExports from "../../web/rhythm-kit.js";
import * as rhythmFiles from "../../web/rhythm-sample.js";
import { blankPhrase } from "../../web/jacquard-take.js";
let archiveBytes, fileWrites=0;
mock.module("../../web/rhythm-sample.js",{exports:{...rhythmFiles,
    rhythmDirectory:async()=>[{id:4,name:"JQ8-GUARD"}],
    fetchRhythmSample:async()=>archiveBytes,
    saveRhythmTake:async()=>{fileWrites++;throw Error("Unexpected SD write");},
}});
let primaryWrites=0, pauseRead, pauseWrite, pauseStatus, failStatus;
const stoppedWts={gen:1,pattern:0,safe:1,armed:0,running:false};
mock.module("../../web/jacquard-record.js",{exports:{jacquardPort:()=>({
    async nativeNotes(){
        if(pauseRead)await pauseRead;
        return {state:{...stoppedWts},notes:{0:{pitch:51,velocity:92,gate:3}}};
    },
    async status(){
        if(pauseStatus)await pauseStatus;
        if(failStatus)throw Error("Rhythm did not answer");
        return {...stoppedWts};
    },
    async commit(){primaryWrites++;if(pauseWrite)await pauseWrite;},
})}});
let rebound;
let project;
mock.module("../../web/rhythm-kit.js", { exports: { ...kitExports, rhythmKit(_access,_out,_report,onBinding) {
    let lost=false;
    rebound=next=>{project=next;onBinding();};
    return {
        binding:()=>project,
        formantSeed:()=>null,
        midiChannelMap:()=>null,
        mixerChannelsReady:()=>false,
        resetKitPort(){},
        receive:()=>true,
        stop:()=>rebound(null),
        loseLink(){lost=true;rebound(null);},
        restore:async()=>{if(!lost)rebound({pack:3,project:7});},
    };
}}});
const { rehearseTrackTwoClock } = await import("../../web/track-two-clock.js");
const { rehearseTrackTwoSwitch } = await import("../../web/track-two-switch.js");
const { encodeTrackTwoAssignment } = await import("../../web/track-two-assignment.js");
const { phraseWave, decodePhraseWave } = await import("../../web/jacquard-live.js");
const legacyPatch = [93,1,41], organPatch = [2,88];
archiveBytes = phraseWave({...blankPhrase(),rackOnly:true,engineSlots:[
    null,{type:2,patch:legacyPatch},null,null,null,null,null,
    {type:7,patch:organPatch,phrase:{...blankPhrase(),notes:{0:{pitch:74,velocity:70,gate:6}}}},
]});
const { connectBridge }=await import("../../web/fm1-bridge.js");
const packet=(...payload)=>[240,125,67,66,111,...payload,247];
const patch=[40,38,0,0,80,52,96,24,0,64];
const defaultBass=[62,38,0,0,80,52,96,24,0,64];
const fake=name=>Object.assign(new EventTarget(),{name,state:"connected",open:async()=>{}});
const input=fake("CircuitBuddy FM-1"),output=fake(input.name);
const inputCR=fake("Circuit Rhythm"),outputCR=fake(inputCR.name);
const sent=[],rhythmSent=[];
const nativeNotes = new Set();
let nativeArmed = false, autoStatus = false, autoProbe = false, dropArm = false, dropClear = false;
let nativePatch, autoPatch=true;
const legacy = (...payload) => [240,125,67,66,...payload,247];
const forced = legacy(80,3,7,1);
const same = (a,b) => a.length===b.length && a.every((v,i)=>v===b[i]);
output.send=m=>{
    sent.push([...m]);
    if (same(m,forced) || !dropClear && same(m,packet(3,1,4))) {
        nativeArmed=false;
        nativeNotes.clear();
    } else if (!dropArm && m[4]===111 && m[5]===1 && m.length===19) {
        nativeArmed=true;
        nativePatch=m.slice(8,-1);
    } else if (autoProbe && same(m,packet(0))) {
        queueMicrotask(()=>forward(input,packet(0,1,1,4)));
    } else if(autoStatus && m[4]===111 && m[5]===4){
        const reply=packet(4,2,1,4,...m.slice(8,12),Number(nativeArmed));
        queueMicrotask(()=>forward(input,reply));
    } else if (autoPatch && m[4]===111 && m[5]===8){
        const reply=packet(8,1,1,4,...m.slice(8,12),Number(nativeArmed),...(nativeArmed?nativePatch:[]));
        queueMicrotask(()=>forward(input,reply));
    } else if (m[4]===111 && m[5]===2 && nativeArmed) {
        if (m[9]) nativeNotes.add(m[8]); else nativeNotes.delete(m[8]);
    }
};
outputCR.send=m=>rhythmSent.push([...m]);
const access=Object.assign(new EventTarget(),{inputs:[input,inputCR],outputs:[output,outputCR]});
navigator.requestMIDIAccess=async()=>access;
globalThis.localStorage={getItem:()=>null,setItem(){}};
const forward=(port,data)=>port.dispatchEvent(new MessageEvent("midimessage",{data:Uint8Array.from(data)}));
const routePackets=()=>sent.filter(m=>m[0]===240&&m[4]===111);
const vanilla=await connectBridge(()=>{});
await new Promise(resolve=>setTimeout(resolve,0));
forward(inputCR,[252]);forward(inputCR,[175,119,9]);
await new Promise(resolve=>setTimeout(resolve,0));
assert.deepEqual(routePackets(),[]);
vanilla();
let route,recorder;
const disconnect=await connectBridge(()=>{},undefined,undefined,undefined,r=>{recorder=r;},{onTrackTwoBass:r=>{route=r;}});
await new Promise(resolve=>setTimeout(resolve,0));
assert(route);
assert.deepEqual(routePackets(),[]);  // Even the opt-in connection doesn't probe automatically.
assert.equal(route.arm(patch),false);
assert(route.probe());
forward(inputCR,packet(0,1,1,4)); // Unrelated port cannot authorize Bass.
assert.equal(route.arm(patch),false);
forward(input,packet(0,1,1,4));
assert(route.arm(patch));
assert(route.note(57,96));
assert(nativeNotes.has(57));
const startRestore=sent.length, originalBinding=project;
assert.equal((await recorder.restore()).name,"JQ8-GUARD");
assert.equal(project,originalBinding); // Same binding object, not project change.
assert.equal(nativeArmed,false);
assert.equal(nativeNotes.size,0);
const restored=sent.slice(startRestore);
assert.equal(restored.filter(m=>same(m,forced)).length,1);
assert(restored.findIndex(m=>same(m,packet(3,1,4)))>=0);
assert(restored.findIndex(m=>same(m,packet(3,1,4)))<restored.findIndex(m=>same(m,forced)));
assert(restored.some(m=>same(m,legacy(81,1,...legacyPatch))));
assert(restored.some(m=>same(m,legacy(74,7,7)))); // Existing Track 8 Organ is restored.
const sentAfterRestore=sent.length;
assert.equal(route.note(57,0),false);
assert.equal(route.note(59,96),false);
assert.equal(sent.length,sentAfterRestore);
assert(route.arm(patch)); // No new capability probe needed, but arm is explicit.
assert(route.note(59,96));
assert(nativeNotes.has(59));
rebound({pack:3,project:8});
assert.equal(route.note(57,0),false);
assert.deepEqual(routePackets(),[packet(0),packet(1,1,4,...patch),packet(2,1,4,57,96),packet(3,1,4),packet(1,1,4,...patch),packet(2,1,4,59,96),packet(3,1,4)]);
assert.deepEqual(rhythmSent.filter(m=>m[0]===240&&m[4]===111),[]);
assert(route.arm(patch));
input.state="disconnected";access.dispatchEvent(new Event("statechange"));
assert.deepEqual(routePackets().at(-1),packet(3,1,4)); // Output still reachable.
assert.equal(route.arm(patch),false);
disconnect();
assert.equal(route.note(57,96),false);
console.log("Opt-in FM-1 bridge isolates Track 2 Bass across actual port dispatch and project changes.");

// Reuse the actual rack-only restore with the higher-level switch and clock.
input.state="connected";
const ownerDisconnect=await connectBridge(()=>{},undefined,undefined,undefined,
    r=>{recorder=r;},{onTrackTwoBass:r=>{route=r;}});
await new Promise(resolve=>setTimeout(resolve,0));
assert(route.probe());
forward(input,packet(0,1,1,4));
const wtsNotes=[];
const switcher=rehearseTrackTwoSwitch({project:()=>project,bass:route,wtsNote:(...m)=>wtsNotes.push(m)});
const phrase={...blankPhrase(),notes:{1:{pitch:58,velocity:89,gate:3}}};
const candidate=encodeTrackTwoAssignment({scope:project,legacy:archiveBytes,assignment:{kind:"bass",patch,phrase}});
const apply=()=>switcher.restoreBass(async()=>candidate,fn=>fn());

// A restore already waiting for its lock must not arm from under a rack reset,
// even while no native Bass lane is armed.
let finishRead, beginLock;
const atLock=new Promise(resolve=>{beginLock=resolve;});
const delayed=switcher.restoreBass(async()=>candidate,fn=>new Promise(resolve=>{
    finishRead=()=>resolve(fn());
    beginLock();
}));
await atLock;
const bindingBefore=project;
await recorder.restore();
assert.equal(project,bindingBefore);
const afterUnarmedReset=routePackets().length;
finishRead();
assert.equal(await delayed,false);
assert.equal(routePackets().length,afterUnarmedReset);

assert(await apply());
const oldTag=switcher.generation();
const hold=switcher.press(oldTag,57,100);
const oldClock=rehearseTrackTwoClock(switcher,oldTag,phrase);
oldClock(250);oldClock(248);
assert(hold && nativeNotes.has(57));
await recorder.restore();
assert.equal(switcher.press(oldTag,57,80),null);
assert.equal(switcher.press(switcher.generation(),57,80),null); // Bass remains chosen.
assert.deepEqual(wtsNotes,[]);
assert(await apply());
const newTag=switcher.generation();
assert.notEqual(newTag,oldTag);
const fresh=switcher.press(newTag,57,101);
assert(fresh && nativeNotes.has(57));
const afterFresh=routePackets().length;
assert.equal(switcher.release(hold),false);
for(let i=0;i<6;i++)oldClock(248);
assert.equal(routePackets().length,afterFresh);
assert(nativeNotes.has(57));
assert(switcher.release(fresh));
assert.equal(nativeNotes.size,0);
assert.deepEqual(switcher.recoverWts(),archiveBytes);
ownerDisconnect();
console.log("Forced restore also retires hold, clock and pending read ownership before a fresh Bass arm.");

// Drive both legacy sources and Bass through the actual Rhythm receiver. Only
// the WTS hardware read/write service is stubbed; the live recorder is real.
const storage=new Map(), reads=()=>new Promise(resolve=>setTimeout(resolve,0));
globalThis.localStorage={getItem:k=>storage.get(k)??null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)};
Object.defineProperty(navigator,"locks",{configurable:true,value:{request:(_name,fn)=>Promise.resolve(fn())}});
let playback;
const liveDisconnect=await connectBridge(()=>{},undefined,undefined,undefined,
    r=>{recorder=r;},{onTrackTwoPlayback:r=>{playback=r;}});
await reads();
const cr=(...bytes)=>forward(inputCR,bytes);
assert(playback, "opt-in live playback API is connected");
const buildReply=()=>{
    const q=routePackets().at(-1);
    assert.deepEqual(q.slice(5,8),[4,1,4]);
    return packet(4,2,1,4,...q.slice(8,12),Number(nativeArmed));
};
const checkNative=async expected=>{
    const pending=playback.inspectNative();
    const answer=buildReply();
    const unrelated=[...answer];unrelated[13]^=1;
    forward(inputCR,unrelated); // A valid-looking status from the wrong port is ignored.
    forward(input,answer);
    assert.deepEqual(await pending,{version:2,armed:expected});
};
await checkNative(false);
const nativeOn=at=>sent.slice(at).some(m=>same(m,[158,51,92]));
let at=sent.length;
cr(158,51,92);
assert(nativeOn(at)); // no owned browser take: forward native Track 7
assert.equal(await playback.selectBass(candidate),false); // no confirmed Stop yet
cr(252);cr(158,51,92);
at=sent.length;
assert.equal(await playback.selectBass(candidate),false); // no capability reply
assert(!sent.slice(at).some(m=>same(m,[142,51,0])));
assert(playback.probe());forward(input,packet(0,1,1,4));
// A version-1 peer must not arm or park WTS for a picker.
at=routePackets().length;
assert.equal(await playback.selectBass(candidate),false);
assert.deepEqual(routePackets().slice(at).map(m=>m[5]),[4]);
autoStatus=true;
cr(142,51,0);
cr(175,119,9);await reads();
forward(input,[175,117,1]);await reads(); // armed, no recording yet
assert.equal(await playback.selectBass(candidate),false);
forward(input,[175,117,1]);await reads(); // disarm without saving

cr(250);cr(248);
assert.equal(await playback.selectBass(candidate),false);
cr(252);
cr(158,51,92);cr(165,24,91);
assert(sent.some(m=>same(m,[158,29,91]))); // split keyboard's other WTS path
at=sent.length;
let releaseRead;
pauseRead=new Promise(resolve=>{releaseRead=resolve;});
cr(175,119,9);forward(input,[175,117,1]); // Waiting for old WTS read, not armed yet.
assert(await playback.selectBass(candidate));
releaseRead();pauseRead=null;await reads();
await checkNative(true);
assert(sent.slice(at).some(m=>same(m,[142,51,0])));
assert(sent.slice(at).some(m=>same(m,[142,29,0])));
at=sent.length;
cr(251);for(let i=0;i<10;i++)cr(248);
assert(!nativeNotes.size);
assert(sent.slice(at).some(m=>same(m,[251]))); // shared transport still reaches FM-1
cr(252);cr(250);
for(let i=0;i<3;i++)cr(248);
cr(250); // repeat while running cannot retrigger the phrase
for(let i=0;i<4;i++)cr(248);
assert(nativeNotes.has(58)); // step 1, tick 6, one Bass note
assert.equal(sent.slice(at).filter(m=>same(m,packet(2,1,4,58,89))).length,1);
cr(158,51,92);cr(165,25,91);cr(175,112,16); // native phrase is ignored; kit traffic survives
assert(!sent.slice(at).some(m=>same(m,[158,30,91])));
cr(165,25,0);cr(165,24,0);
assert(!nativeOn(at));
assert(sent.slice(at).some(m=>same(m,legacy(62,0))));
assert.equal(await playback.selectWts(),null); // cannot change owner while running
cr(252);assert.equal(nativeNotes.size,0);
assert.deepEqual(await playback.selectWts(),archiveBytes);
at=sent.length;
cr(251);cr(158,51,92);cr(248);assert(!nativeOn(at));
cr(252);
cr(250);at=sent.length;cr(158,51,92);assert(nativeOn(at));
cr(252);

// The owned browser take, rather than the native stream, supplies WTS.
const draftKey="CircuitBuddy.Jacquard.3.7";
const draft=JSON.stringify({...blankPhrase(),notes:{0:{pitch:60,velocity:82,gate:5}}});
storage.set(draftKey,draft);
cr(207,7);cr(175,119,9);await reads();
cr(250);at=sent.length;cr(248);cr(158,51,92);
assert(sent.slice(at).some(m=>same(m,[158,60,82])));
assert(!nativeOn(at));
cr(252);
await recorder.restore(); // give Track 8 an actual Organ phrase at this downbeat
assert(await playback.selectBass(candidate));
at=sent.length;
forward(input,[175,117,1]);
cr(250);cr(171,65,1);cr(176,22,80);
forward(input,[158,65,110]);forward(input,[190,22,95]);
forward(input,[175,117,6]);
for(let i=0;i<101;i++)cr(248);
cr(158,51,92);cr(252);
assert(!sent.slice(at).some(m=>m[0]===158 && [51,60,65].includes(m[1])));
assert(sent.slice(at).some(m=>same(m,packet(2,1,4,58,89))));
assert(sent.slice(at).some(m=>same(m,[159,74,70]))); // Track 8's Organ played, not just transport
assert.equal(storage.get(draftKey),draft);
assert.equal(primaryWrites,0);
await assert.rejects(recorder.archive(),/Return Track 2 to WTS/);
// Rack-only restore retires Bass; it must not unpark legacy WTS in the same project.
autoStatus=false;
const preRestoreStatus=playback.inspectNative(), preRestoreReply=buildReply();
await recorder.restore();
forward(input,preRestoreReply);
assert.equal(await preRestoreStatus,null);
await checkNative(false);
autoStatus=true;
cr(250);at=sent.length;
for(let i=0;i<10;i++)cr(248);
cr(158,51,92);cr(252);
assert(!sent.slice(at).some(m=>m[0]===158 || m[4]===111 && m[5]===2));
assert.deepEqual(await playback.selectWts(),archiveBytes);
cr(250);at=sent.length;cr(248);
assert(sent.slice(at).some(m=>same(m,[158,60,82])));
cr(252);

// Wait for a legitimate earlier WTS write; Bass must not take the lane while
// the recorder is committing, even though the transport just stopped.
let releaseWrite, writeBegan;
const began=new Promise(resolve=>{writeBegan=resolve;});
pauseWrite={then(resolve){writeBegan();releaseWrite=resolve;}};
forward(input,[175,117,1]);await reads();
cr(250);cr(248);forward(input,[158,64,110]);cr(248);forward(input,[142,64,0]);cr(252);
await began;
assert.equal(primaryWrites,1);
assert.equal(await playback.selectBass(candidate),false);
releaseWrite();pauseWrite=null;await reads();
assert(await playback.selectBass(candidate));
// New project retires Bass and can use its own WTS, not the old browser draft.
rebound({pack:3,project:8});
cr(250);at=sent.length;cr(248);cr(158,51,92);
assert(nativeOn(at));
assert(!sent.slice(at).some(m=>m[4]===111 && m[5]===2 || same(m,[158,60,82])));
cr(252);
rebound({pack:3,project:7});
cr(252);

// A dropped arm is read back as disarmed. Neither clock nor WTS takes the
// lane back until the stopped switch-back confirms which engine owns it.
dropArm=true;
assert.equal(await playback.selectBass(candidate),false);
dropArm=false;
assert.equal(nativeArmed,false);
at=sent.length;cr(250);for(let i=0;i<14;i++)cr(248);cr(158,51,92);cr(252);
assert(!nativeOn(at) && !sent.slice(at).some(m=>m[4]===111 && m[5]===2));
assert.deepEqual(await playback.selectWts(),archiveBytes);

// Start while awaiting an arm reply. Even a valid late "armed" reply cannot
// install the clock over running transport or enable a second switch.
autoStatus=false;
const starting=playback.selectBass(candidate);
await reads();forward(input,buildReply()); // disarmed preflight
await reads();
assert(nativeArmed);
const confirmed=buildReply();
assert.equal(await playback.selectWts(),null);
cr(250);at=sent.length;for(let i=0;i<14;i++)cr(248);cr(158,51,92);
assert(!nativeOn(at) && !sent.slice(at).some(m=>m[4]===111 && m[5]===2));
forward(input,confirmed);
assert.equal(await starting,false);
assert(!nativeArmed);
cr(252);autoStatus=true;
assert.deepEqual(await playback.selectWts(),archiveBytes);

// Same binding, but a rack reload retires the in-flight arm. Deliver the
// old positive reply anyway; it must not install an obsolete clock.
autoStatus=false;
const resetWhileStarting=playback.selectBass(candidate);
await reads();forward(input,buildReply());
await reads();
const staleArmed=buildReply();
assert(nativeArmed);
await recorder.restore();
forward(input,staleArmed);
assert.equal(await resetWhileStarting,false);
assert(!nativeArmed);
at=sent.length;cr(250);for(let i=0;i<14;i++)cr(248);cr(158,51,92);cr(252);
assert(!nativeOn(at) && !sent.slice(at).some(m=>m[4]===111 && m[5]===2));
autoStatus=true;
assert.deepEqual(await playback.selectWts(),archiveBytes);

// A lost clear stays parked even when the performer starts playback.
// After another verified clear, only a fresh Start may restore WTS.
assert(await playback.selectBass(candidate));
dropClear=true;
assert.equal(await playback.selectWts(),null);
assert(nativeArmed);
at=sent.length;cr(250);for(let i=0;i<14;i++)cr(248);cr(158,51,92);cr(252);
assert(!nativeOn(at) && !sent.slice(at).some(m=>m[4]===111 && m[5]===2));
dropClear=false;
assert.deepEqual(await playback.selectWts(),archiveBytes);
assert(!nativeArmed);
at=sent.length;cr(251);cr(158,51,92);assert(!nativeOn(at));cr(252);
cr(250);at=sent.length;cr(158,51,92);assert(nativeOn(at));cr(252);
// Start Bass without a file. If the Rhythm can't confirm the original
// WTS context, leave its native playback alone and never send the arm.
rebound({pack:3,project:9});cr(175,119,9);await reads();cr(252);
const writesBeforeSession=primaryWrites;
failStatus=true;
at=routePackets().length;
assert.equal(await playback.selectBass(),false);
assert.deepEqual(routePackets().slice(at).map(m=>m[5]),[4]);
failStatus=false;
at=sent.length;cr(250);cr(158,51,92);assert(nativeOn(at));cr(252);

// Same pack and project numbers, but a new binding during readback.
let releaseStatus;
pauseStatus=new Promise(resolve=>{releaseStatus=resolve;});
const staleSession=playback.selectBass();await reads();
rebound({pack:3,project:9});
releaseStatus();pauseStatus=null;
assert.equal(await staleSession,false);
assert(!nativeArmed);
cr(175,119,9);await reads();cr(252);
at=routePackets().length;
assert(await playback.selectBass());
assert(routePackets().slice(at).some(m=>same(m,packet(1,1,4,...defaultBass))));
at=sent.length;cr(250);for(let i=0;i<14;i++)cr(248);cr(158,51,92);cr(252);
assert(!nativeOn(at) && !sent.slice(at).some(m=>m[4]===111 && m[5]===2));
const nativeLegacy=decodePhraseWave(await playback.selectWts());
assert.equal(nativeLegacy.rackOnly,true); // not a complete backup of native patterns
assert.deepEqual(nativeLegacy.notes,{});
assert.deepEqual(nativeLegacy.engineSlots,[null,{type:2,patch:[32,1,70]}]);
cr(250);at=sent.length;cr(158,51,92);assert(nativeOn(at));cr(252);

const ownedKey="CircuitBuddy.Jacquard.3.10";
const owned={...blankPhrase(),bars:2,notes:{0:{pitch:60,velocity:80,gate:7,scan:41}},
    chords:{0:[{pitch:64,velocity:77,gate:9}]},automation:{0:{22:41}}};
storage.set(ownedKey,JSON.stringify(owned));
const ownedPatch={type:2,patch:[91,2,63],arp:3};
storage.set("CircuitBuddy.Slots.3.10",JSON.stringify([null,ownedPatch]));
rebound({pack:3,project:10});cr(175,119,9);await reads();cr(252);
assert(await playback.selectBass());
const edited=[43,34,1,0,80,57,96,24,0,64];
const answerPatch=()=>{
    const q=routePackets().at(-1);
    assert.deepEqual(q.slice(5,8),[8,1,4]);
    return packet(8,1,1,4,...q.slice(8,12),1,...edited);
};
autoPatch=false; nativePatch=edited;
const requestPatch=playback.readBassPatch();
await reads();
const patchAnswer=answerPatch();
const wrongPatch=[...patchAnswer];wrongPatch[14]=99;
forward(inputCR,wrongPatch);
forward(input,patchAnswer);
assert.deepEqual(await requestPatch,edited); // Not the default starting candidate.
const afterRead=routePackets().length;
cr(250);
assert.equal(await playback.readBassPatch(),null);
assert.equal(routePackets().length,afterRead);
cr(252);
const crossing=playback.readBassPatch();
await reads();
const late=answerPatch();
cr(250);cr(252);
forward(input,late);
assert.equal(await crossing,null); // A later Stop does not revive an older request.

const denied=playback.selectWts();
await reads();
const q=routePackets().at(-1);
assert.equal(q[5],8);
forward(input,packet(8,1,1,4,...q.slice(8,12),0)); // No usable patch.
assert.equal(await denied,null);
assert(nativeArmed);
assert.equal(routePackets().at(-1)[5],8); // No clear sent.
const crossedSwitch=playback.selectWts();
await reads();
const beforeRestart=answerPatch();
cr(251);cr(252);
forward(input,beforeRestart);
assert.equal(await crossedSwitch,null);
assert(nativeArmed);
assert.equal(routePackets().at(-1)[5],8); // Continue → Stop is a different interval too.
const duplicateStop=playback.readBassPatch();
await reads();
cr(252);
forward(input,answerPatch());
assert.deepEqual(await duplicateStop,edited); // A repeated Stop is still the same interval.
autoPatch=true;
const legacyBytes=await playback.selectWts();
const ownedLegacy=decodePhraseWave(legacyBytes);
const {engineSlots,...restoredDraft}=ownedLegacy;
assert.deepEqual(restoredDraft,owned);
assert.deepEqual(engineSlots,[null,ownedPatch]); // no kit, Track 8 or other rack material
assert.equal(storage.get(ownedKey),JSON.stringify(owned));
assert.equal(primaryWrites,writesBeforeSession);
assert.equal(fileWrites,0);
cr(250);at=sent.length;cr(248);cr(252);
assert(sent.slice(at).some(m=>same(m,[158,60,80])));
assert(sent.slice(at).some(m=>same(m,[158,64,77])));
assert(await playback.selectBass()); // no need to reselect the current Rhythm track
assert.deepEqual(nativePatch,edited);
assert.deepEqual(await playback.selectWts(),legacyBytes);
const importedPhrase={...blankPhrase(),notes:{0:{pitch:66,velocity:87,gate:6}}};
const withPhrase=encodeTrackTwoAssignment({scope:project,legacy:legacyBytes,assignment:{
    kind:"bass",patch,phrase:importedPhrase,
}});
assert(await playback.selectBass(withPhrase)); // Explicit assignment supersedes the parked draft.
assert.deepEqual(nativePatch,patch);
nativePatch=edited;
assert.deepEqual(await playback.selectWts(),legacyBytes);
assert(await playback.selectBass());
assert.deepEqual(nativePatch,edited);
cr(250);at=sent.length;cr(248);cr(252);
assert(sent.slice(at).some(m=>same(m,packet(2,1,4,66,87)))); // Retained the assigned phrase as well.
assert.deepEqual(await playback.selectWts(),legacyBytes);
rebound({...project});cr(175,119,9);await reads();cr(252);
assert(await playback.selectBass());
assert.deepEqual(nativePatch,defaultBass); // Never recall across a same-number reload.
// The bridge observes the keybed, not the sequenced Bass MIDI route.
const observed=[];
const beginCapture=async()=>{
    const pending=playback.captureBassKeys(edge=>observed.push(edge));
    await reads();
    const q=routePackets().at(-1);
    assert.deepEqual(q.slice(5,8),[9,1,4]);
    const token=q.slice(8,12);
    assert.equal(q[12],1);
    const reply=packet(9,1,1,4,...token,1);
    forward(inputCR,reply); // Same payload on the wrong input is not an ACK.
    forward(input,reply);
    const lease=await pending;
    assert(lease);
    return {lease,token,edge:(sequence,key,pitch,velocity)=>packet(10,1,1,4,...token,sequence,key,pitch,velocity),
        seal:(accepted,count)=>packet(11,1,1,4,...token,accepted,count&127,count>>7)};
};
const captureStart=routePackets().length;
const captured=await beginCapture();
assert.equal(await playback.captureBassKeys(()=>{}),null); // One owner at a time.
forward(inputCR,captured.edge(0,7,60,114));
forward(input,captured.edge(0,7,60,114));
forward(input,captured.edge(1,19,60,100)); // Same pitch, distinct physical keys.
forward(input,captured.edge(2,7,60,0));
const completeCapture=captured.lease.finish();
assert.deepEqual(routePackets().at(-1),packet(11,1,4,...captured.token));
forward(input,captured.edge(3,19,60,0)); // Already in transit when asked to seal.
forward(input,captured.seal(1,4));
assert.equal(await completeCapture,true);
assert.deepEqual(observed.map(({key,pitch,velocity})=>[key,pitch,velocity]),[[7,60,114],[19,60,100],[7,60,0],[19,60,0]]);
assert(!routePackets().slice(captureStart).some(m=>m[5]===2)); // Never echo observed keys.

const wrapped=await beginCapture();
for(let i=0;i<130;i++)forward(input,wrapped.edge(i&127,7,60,i%2?0:114));
const wrappedDone=wrapped.lease.finish();
forward(input,wrapped.seal(1,130));
assert.equal(await wrappedDone,true);
const wrappedLoss=await beginCapture();
forward(input,wrappedLoss.edge(0,7,60,114));
forward(input,wrappedLoss.edge(1,7,60,0));
const wrappedLossDone=wrappedLoss.lease.finish();
forward(input,wrappedLoss.seal(1,130)); // A whole 128-event gap also fails the total.
assert.equal(await wrappedLossDone,false);
const dropped=await beginCapture();
forward(input,dropped.edge(0,7,60,114));
const incomplete=dropped.lease.finish();
forward(input,dropped.seal(1,2)); // Last release went missing: no accepted take.
assert.equal(await incomplete,false);
const gap=await beginCapture();
forward(input,gap.edge(2,7,60,114));
assert.equal(await gap.lease.done,false);
const cancelled=await beginCapture();
const pendingSeal=cancelled.lease.finish();
forward(input,packet(9,1,1,4,...cancelled.token,0)); // Focus loss is not a final seal.
assert.equal(await pendingSeal,false);
const cancelledStart=playback.captureBassKeys(()=>assert.fail("Retired capture delivered a key"));
await reads();
const retiredToken=routePackets().at(-1).slice(8,12);
cr(250);cr(252);
forward(input,packet(9,1,1,4,...retiredToken,1));
assert.equal(await cancelledStart,null);
assert.deepEqual(routePackets().at(-1),packet(9,1,4,...retiredToken,0));
const staleCapture=await beginCapture();
rebound({...project});
forward(input,staleCapture.edge(0,7,60,114));
assert.equal(await staleCapture.lease.done,false);
cr(175,119,9);await reads();cr(252);
assert(await playback.selectBass());
autoPatch=false;
const beforeResetPatch=playback.readBassPatch();await reads();
const stalePatch=answerPatch();
rebound({...project}); // Same slot, different session.
forward(input,stalePatch);
assert.equal(await beforeResetPatch,null);
assert.equal(await playback.readBassPatch(),null);
autoPatch=true;
liveDisconnect();
console.log("Rhythm receiver selects exactly one Track 2 source and keeps the parked WTS take read-only.");

// The real bridge options and MIDI event handlers, not the manual API.
autoProbe=false;
const pickerDisconnect=await connectBridge(()=>{},undefined,undefined,undefined,undefined,{trackTwoPicker:true});
await reads();
const opens=()=>routePackets().filter(m=>m[5]===5);
const results=()=>routePackets().filter(m=>m[5]===7);
const intent=(opening,choice)=>packet(6,1,4,...opening.slice(8,12),choice);
const result=(opening,choice)=>packet(7,1,4,...opening.slice(8,12),choice);
const beforeOpen=opens().length, beforeResult=results().length, writesBeforePicker=primaryWrites;
cr(250);cr(175,119,9);cr(175,108,7);await reads();
assert.equal(opens().length,beforeOpen); // A playing lane can't open a switch on tap or hold.
cr(252);cr(175,119,9);await reads();
assert.equal(opens().length,beforeOpen); // Tap only focuses Track 2 even when stopped.
cr(175,108,7);await reads();
assert.equal(opens().length,beforeOpen); // No capability reply, so no picker.
assert(same(routePackets().at(-1),packet(0)));
await new Promise(resolve=>setTimeout(resolve,800));
autoProbe=true;
at=sent.length;cr(175,119,9);await reads();
assert.equal(opens().length,beforeOpen); // Tap focuses Track 2 without opening the picker.
assert.deepEqual(sent.slice(at).filter(m=>m[0]===240&&m[4]===65).slice(0,1),[legacy(65,1,2)]);
for(const msg of [[175,119,9],[175,108,7],[175,108,4],[175,108,5],[175,108,6]]){
    forward(input,msg);
}
for(const msg of [[175,108,4],[175,108,5],[175,108,6]]){
    cr(...msg);
}
await reads();
assert.equal(opens().length,beforeOpen);
assert(!nativeArmed);
at=sent.length;cr(175,108,7);await reads();
assert.equal(opens().length,beforeOpen+1);
const openBass=opens().at(-1);
assert.deepEqual(sent.slice(at).filter(m=>m[0]===240&&[65,111].includes(m[4])).slice(0,2),[
    packet(0),openBass,
]);
assert(!nativeArmed);
cr(175,108,7);await reads(); // Native may still be displaying the original token.
assert.equal(opens().length,beforeOpen+2);
forward(inputCR,intent(openBass,1));
forward(input,packet(6,1,4,0,0,0,0,1));
await reads();assert.equal(results().length,beforeResult);assert(!nativeArmed);
forward(input,intent(openBass,1));forward(input,intent(openBass,1));await reads();
assert(nativeArmed);
assert.deepEqual(results().slice(beforeResult),[result(openBass,1)]);
cr(175,108,7);await reads();
const openWhilePlaying=opens().at(-1);
cr(250);forward(input,intent(openWhilePlaying,0));await reads();
assert(nativeArmed); // SEL while playback is running must not switch or write.
assert.deepEqual(results().at(-1),result(openWhilePlaying,2));
cr(252);cr(175,108,7);await reads();
const openWts=opens().at(-1);
forward(input,intent(openWts,0));await reads();
assert(!nativeArmed);
assert.deepEqual(results().at(-1),result(openWts,0));
cr(175,108,7);await reads();
const alreadyWts=opens().at(-1);
forward(input,intent(alreadyWts,0));await reads();
assert.deepEqual(results().at(-1),result(alreadyWts,0));

cr(175,108,7);await reads();
const staleTap=opens().at(-1);
cr(175,119,9);await reads(); // Tapping Track 2 retires the old offer without opening a new one.
assert.equal(opens().length,beforeOpen+6);
forward(input,intent(staleTap,1));await reads();
assert(!nativeArmed);

cr(175,108,7);await reads();
const staleFocus=opens().at(-1);
cr(175,119,15);cr(175,119,9);cr(175,108,7);await reads();
const freshOpen=opens().at(-1);
const nResults=results().length;
forward(input,intent(staleFocus,1));await reads();
assert(!nativeArmed);assert.equal(results().length,nResults);
dropArm=true;forward(input,intent(freshOpen,1));await reads();dropArm=false;
assert(!nativeArmed);assert.deepEqual(results().at(-1),result(freshOpen,2));

cr(175,108,7);await reads();
const staleProject=opens().at(-1);
rebound({pack:3,project:7});cr(252);cr(175,119,9);cr(175,108,7);await reads();
const nNewResults=results().length;
forward(input,intent(staleProject,1));await reads();
assert(!nativeArmed);assert.equal(results().length,nNewResults);

// The choice reached the right bridge, but lost focus while its native
// read was pending. It must not arm and must not answer the old modal.
const pendingOpen=opens().at(-1), beforePending=routePackets().length;
autoStatus=false;forward(input,intent(pendingOpen,1));await reads();
const pendingReply=buildReply();
cr(175,119,15);forward(input,pendingReply);autoStatus=true;await reads();
assert(!nativeArmed);
assert(!routePackets().slice(beforePending).some(m=>m[5]===1 || m[5]===7));

cr(175,108,7);await reads();
const beforeDisconnect=opens().at(-1), packetsBeforeDisconnect=routePackets().length;
inputCR.state="disconnected";access.dispatchEvent(new Event("statechange"));
forward(input,intent(beforeDisconnect,1));await reads();
assert(!routePackets().slice(packetsBeforeDisconnect).some(m=>m[5]===1 || m[5]===7));
assert.equal(primaryWrites,writesBeforePicker);assert.equal(fileWrites,0);
pickerDisconnect();
console.log("Track 2 hold opens the opt-in FM-1 picker once, tap only focuses, and SEL-only choices write.");
