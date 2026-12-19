import assert from "node:assert/strict";
import {liveJacquard} from "../../web/jacquard-live.js";

const layout=JSON.stringify({shape:1,pads:[0,1,2,8,9,10,16,17]});
globalThis.localStorage={getItem:()=>layout};
let portQueries=0;
const record=liveJacquard({fm:{send(){}},binding:()=>null,report(){},
  ports(){portQueries++;return {};}});
record.receiveCR([250]);
record.receiveCR([248]);
for(let pass=0;pass<3;pass++){
  record.receiveCR([175,112,24]); // Native kit status, transport playing.
  record.receiveCR([175,112,0]);  // Leave kit.
}
record.receiveCR([175,112,16]); // A stale idle packet while the clock is still playing.
await new Promise(resolve=>setTimeout(resolve,0));
assert.equal(portQueries,0,"changing focus during playback must not start a module configuration");
record.receiveCR([252]);
record.receiveCR([175,112,16]);
await new Promise(resolve=>setTimeout(resolve,0));
assert.equal(portQueries,1,"saved layout can be restored while stopped");
record.stop();
console.log("Kit focus changes preserve running transport.");
