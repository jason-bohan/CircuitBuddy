// These filenames are reserved for silent CircuitBuddy state WAVs.
// Filter only the playable views; the raw card directory still owns every slot.
export function isBuddyStateName(name){
  const stem=String(name).replace(/^\d+_/,"");
  const state=/^CB (?:Parts|Knobs|Title) ([0-9]{2})-([0-9]{4})\.wav$/i.exec(stem);
  if(state)return state[0]===stem && +state[1]>=1 && +state[1]<=64 && +state[2]>=1;
  const archive=/^JQ([1-9][0-9]?)-[0-9a-z]{1,13}\.wav$/i.exec(stem);
  return !!archive && archive[0]===stem && +archive[1]<=64;
}
