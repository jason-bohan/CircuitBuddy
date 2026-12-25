import assert from "node:assert/strict";
import {isBuddyStateName} from "../../web/rhythm-state-names.js";

for(const name of ["00_CB Parts 06-0001.wav","CB Knobs 64-9999.WAV","004_cb parts 01-0001.wav",
  "JQ6-mabc1234.wav","002_jq64-abc.wav","08_CB Title 06-0001.wav"])assert.equal(isBuddyStateName(name),true,name);
for(const name of ["CB Parts 00-0001.wav","CB Knobs 65-0001.wav","CB Parts 06-0000.wav",
  "CB Parts 06-0001 remix.wav","JQ65-mabc1234.wav","JQ0-a.wav","JQ01-a.wav","JQ6-.wav",
  "JQ6-mabc1234.wav\n","CB Knobs session.wav","CB Parts 6-0001.wav","CB Parts 06-0001.WAV.bak",
  "JQ6-a_b.wav","CB Title 00-0001.wav","CB Title 06-0000.wav","Drum.wav"])assert.equal(isBuddyStateName(name),false,name);
console.log("Reserved Buddy filenames: exact metadata names only; other sample names preserved.");
