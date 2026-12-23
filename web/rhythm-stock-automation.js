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

// A manual preview has no transport history. Use the initial traversal of
// the configured range; Random and out-of-range previews use local points
// only rather than inventing a predecessor. The scheduler remains unchanged.
function previewPoints(readStep,column,{start,end},order,field){
  const point=c=>readStep(c)?.[field]??{};
  if(column<start||column>end||order==="random")return {...point(column)};
  const points={};
  if(order==="reverse"){
    for(let c=end;c>=column;c--)Object.assign(points,point(c));
  }else{
    for(let c=start;c<=column;c++)Object.assign(points,point(c));
  }
  return points;
}
export function stockPreviewMacroPoints(readStep,column,bounds,order){
  return previewPoints(readStep,column,bounds,order,"stockMacroAutomation");
}
export function stockPreviewMixerPoints(readStep,column,bounds,order){
  return previewPoints(readStep,column,bounds,order,"stockMixerAutomation");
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

// Track actual lane visits, not the global transport cursor. Writes only
// audible visits (not events scheduled ahead of the audio clock).
export class StockMacroLiveCapture{
  constructor(lane,now){this.lane=lane;this.lastAt=now;this.points={};}
  turn(index,value){this.points[index]=value;}
  due(visits,now){
    const columns=visits.filter(visit=>visit.at>this.lastAt&&visit.at<=now).map(visit=>visit.column);
    this.lastAt=Math.max(now,this.lastAt);
    return columns;
  }
  release(index){delete this.points[index];}
  get active(){return Object.keys(this.points).length>0;}
}
export function writeStockMacroPoints(step,points){
  if(!Object.entries(points).some(([key,value])=>step.stockMacroAutomation?.[key]!==value))return step;
  return {...step,stockMacroAutomation:{...step.stockMacroAutomation,...points}};
}

export function validStockMixerAutomation(points){
  return points!==null&&typeof points==="object"&&!Array.isArray(points)&&
    Object.keys(points).length>0&&Object.entries(points).every(([key,value])=>
      Number.isInteger(value)&&(["volume","delay","reverb"].includes(key)?value>=0&&value<=127:key==="pan"&&value>=-100&&value<=100));
}
export function stockMixerAudioPoint(points){
  const result={};
  if(points.volume!==undefined)result.volume=points.volume;
  if(points.pan!==undefined)result.pan=points.pan/100;
  for(const kind of ["delay","reverb"])if(points[kind]!==undefined)result[kind]=points[kind];
  return result;
}

export function writeStockMixerPoints(step,points){
  if(!Object.entries(points).some(([key,value])=>step.stockMixerAutomation?.[key]!==value))return step;
  return {...step,stockMixerAutomation:{...step.stockMixerAutomation,...points}};
}

export function clearStockMixerPoint(step,kind){
  if(!Object.hasOwn(step.stockMixerAutomation??{},kind))return step;
  const {stockMixerAutomation,...rest}=step,points={...stockMixerAutomation};
  delete points[kind];
  return Object.keys(points).length?{...rest,stockMixerAutomation:points}:rest;
}
