import assert from "node:assert/strict";
import {test} from "node:test";
import {blankPhrase} from "../../web/jacquard-take.js";
import {trackTwoBassRoute} from "../../web/track-two-bass.js";
import {materializeTrackTwoTake} from "../../web/track-two-take.js";

const packet = (...p) => [240,125,67,66,111,...p,247];
const patch = [40,38,0,0,80,52,96,24,0,64];

async function receiveTake([on, off], reload = false) {
    let binding = {pack:2, project:4}, now = -15;
    const sent = [], observed = [];
    const route = trackTwoBassRoute({
        send: p => sent.push(p), online: () => true,
        project: () => binding, clock: () => now,
    });
    assert(route.probe());
    assert(route.receive(packet(0,1,1,4)));
    assert(route.arm(patch));
    const subscribed = route.captureKeys(edge => observed.push(edge));
    const tag = sent.at(-1).slice(8,12);
    assert(route.receive(packet(9,1,1,4,...tag,1)));
    const lease = await subscribed;
    assert(lease);
    now = on;
    assert(route.receive(packet(10,1,1,4,...tag,0,7,60,96)));
    // The release was already in transit when the browser asked to Finish.
    now = off - 1;
    const finished = lease.finish();
    assert.deepEqual(sent.at(-1), packet(11,1,4,...tag));
    now = off;
    assert(route.receive(packet(10,1,1,4,...tag,1,7,60,0)));
    if (reload) binding = {...binding}; // Same pack/project numbers, new owner.
    assert.equal(route.receive(packet(11,1,1,4,...tag,1,2,0)), !reload);
    assert(!sent.some(msg => msg[5] === 2), "observing a key must not echo MIDI");
    return {observed, sealed: await finished};
}

const tempoMap = (tick, changes) => changes && tick >= 48 ? 48*21 + (tick-48)*14 : tick*21;
const baselinePhrase = () => {
    const phrase = blankPhrase();
    phrase.notes[6] = {pitch:42, velocity:77, gate:4};
    phrase.automation[36] = {16:62};
    return phrase;
};

for (const scenario of [
    {name:"early sixteenth", a:[2,4], b:[3,5], steps:[0,1]},
    {name:"last step or downbeat", a:[92,94], b:[93,95], steps:[15,0]},
    {name:"first changed-tempo subdivision", a:[50,52], b:[51,53], steps:[8,9], changes:true},
    {name:"different release at the same onset", a:[30,32], b:[30,33], steps:[5,5]},
]) {
    test("the real seal cannot resolve " + scenario.name, async () => {
        const {a,b,steps,changes} = scenario;
        const received = b.map(t => tempoMap(t,changes) + 4);
        for (const ticks of [a,b]) {
            // Both physical histories fit the same callback trace with
            // non-negative delivery delay. These are not measured limits.
            assert(ticks.every((t,i) => received[i] >= tempoMap(t,changes)));
            assert(tempoMap(ticks[1],changes) < received[1]-1);
        }
        const {observed,sealed} = await receiveTake(received);
        assert.deepEqual(observed, [
            {key:7,pitch:60,velocity:96,time:received[0]},
            {key:7,pitch:60,velocity:0,time:received[1]},
        ]);
        assert.equal(sealed,true);
        const baseline = baselinePhrase();
        // Honest v1 callback data cannot be passed as transport-timed edges.
        assert.equal(materializeTrackTwoTake(baseline,observed,96,sealed),null);
        const candidates = [a,b].map(ticks => materializeTrackTwoTake(baseline,
            observed.map((edge,i) => ({...edge,tick:ticks[i]})),96,sealed));
        for (const [i,result] of candidates.entries()) {
            assert.equal(result.notes[steps[i]]?.pitch,60);
            assert.deepEqual(result.notes[6],baseline.notes[6]);
            assert.deepEqual(result.automation,baseline.automation);
        }
        assert.notDeepEqual(...candidates,"the identical wire data permits different phrases");
        assert.deepEqual(baseline,baselinePhrase());
    });
}

test("a same-number project reload during Finish retires an otherwise valid seal", async () => {
    const {observed,sealed} = await receiveTake([67,109],true);
    assert.equal(observed.length,2);
    assert.equal(sealed,false);
    const baseline = baselinePhrase();
    const edges = observed.map((edge,i) => ({...edge,tick:3+2*i}));
    assert.equal(materializeTrackTwoTake(baseline,edges,96,sealed),null);
    assert.deepEqual(baseline,baselinePhrase());
});
