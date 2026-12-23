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

// Copy on write: other macro points and the step trigger stay intact.
export function clearStockMacroPoint(step,index){
  if(!Object.hasOwn(step.stockMacroAutomation??{},index))return step;
  const {stockMacroAutomation,...rest}=step,points={...stockMacroAutomation};
  delete points[index];
  return Object.keys(points).length?{...rest,stockMacroAutomation:points}:rest;
}

// A threshold is measured as relative knob travel, even at a hard stop.
// Lock the direction on first motion to avoid resetting the base parameter
// because of small corrections during a counterclockwise clear gesture.
export class StockMacroClearGesture{
  constructor(span){this.threshold=Math.ceil(span*.2);this.direction=0;this.travel=0;this.done=false;}
  turn(delta){
    if(this.done||!delta)return null;
    this.direction ||= Math.sign(delta);
    if(this.direction>0){this.done=true;return "default";}
    this.travel=Math.max(0,this.travel-delta);
    if(this.travel<this.threshold)return null;
    this.done=true;return "automation";
  }
}
