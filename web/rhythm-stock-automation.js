// Stock sample macros are sparse automation points (not Buddy insert FX locks).
export function validStockMacroAutomation(points){
  return points!==null&&typeof points==="object"&&!Array.isArray(points)&&
    Object.keys(points).length>0&&Object.keys(points).length<=8&&
    Object.entries(points).every(([key,value])=>/^[0-7]$/.test(key)&&Number.isInteger(value)&&value>=0&&value<=127);
}
export function stockMacroAt(base,points){
  const values=[...base];
  for(const [key,value] of Object.entries(points??{}))values[Number(key)]=value;
  return values;
}
export function applyStockMacroPoint(current,step,muted=false){
  return !muted&&step?.stockMacroAutomation?{...current,...step.stockMacroAutomation}:current;
}
