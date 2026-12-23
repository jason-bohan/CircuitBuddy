// Default pack's sixteen performance slots; custom pack editing is separate.
export const LATCH_PAD=16,GATER_PAD=27,BEAT_REPEAT_PAD=19,PHASER_PAD=29,REVERSER_PAD=23,VINYL_PAD=31;
// Tempo divisions of one quarter-note beat (1/4, 1/8, 1/16, 1/32).
export const GATER_DIVISIONS=Object.freeze({25:1,26:2,27:4,28:8});
// Triplets are three/six repeats per quarter beat, rather than 2/4.
export const BEAT_REPEAT_DIVISIONS=Object.freeze({17:1,18:2,19:4,20:8,21:3,22:6});
export const BEAT_REPEAT_LABELS=Object.freeze({17:"1/4",18:"1/8",19:"1/16",20:"1/32",21:"1/8T",22:"1/16T"});
export const REVERSER_DIVISIONS=Object.freeze({23:1,24:4});
export const REVERSER_LABELS=Object.freeze({23:"1/4",24:"1/16"});
export const PHASER_VARIANTS=Object.freeze({29:1,30:2});
export const PHASER_LABELS=Object.freeze({29:"Light",30:"Heavy"});
export const VINYL_VARIANTS=Object.freeze({31:1,32:2});
export const VINYL_LABELS=Object.freeze({31:"Light",32:"Heavy"});

// Simulator-only pack slot assignments. The stable preset codes bind the
// UI, audio model and latch validation; a project's layout token is evidence,
// never an authority to change the pack.
const FAMILY_PRESETS=[
  ["repeat","Beat Repeat","repeat-pad",BEAT_REPEAT_DIVISIONS,BEAT_REPEAT_LABELS],
  ["reverser","Reverser","reverser-pad",REVERSER_DIVISIONS,REVERSER_LABELS],
  ["gater","Gater","gater-pad",GATER_DIVISIONS,Object.fromEntries(Object.entries(GATER_DIVISIONS).map(([pad,division])=>[pad,`1/${division*4}`]))],
  ["phaser","Phaser","phaser-pad",PHASER_VARIANTS,PHASER_LABELS],
  ["vinyl","Vinyl","vinyl-pad",VINYL_VARIANTS,VINYL_LABELS],
  // Digitise has no factory slot; this entry defines its custom-map preset only.
  ["digitise","Digitise","digitise-pad",{0:1},{0:"Lo-fi"}],
  ["autofilter","Auto Filter","autofilter-pad",{0:1},{0:"Low-pass"}],
];
export const DEFAULT_GRID_SLOTS=Object.freeze(Array.from({length:16},(_,i)=>{
  const pad=i+17, [family,,,values]=FAMILY_PRESETS.find(([, , ,values])=>Object.hasOwn(values,pad));
  return family+":"+values[pad];
}));
const GRID_PRESETS=Object.freeze(Object.fromEntries(FAMILY_PRESETS.flatMap(([family,name,css,values,labels],index)=>
  Object.entries(values).map(([pad,value])=>[family+":"+value,Object.freeze({family,index,name,css,value,label:labels[pad]})]))));
export function gridPreset(code){return typeof code==="string"&&Object.hasOwn(GRID_PRESETS,code)?GRID_PRESETS[code]:null;}
export function validGridSlots(slots){return Array.isArray(slots)&&slots.length===16&&
  Array.from(slots).every(code=>code===null||gridPreset(code)!==null);}
export const gridLayoutKey=slots=>slots.map(code=>code??"-").join("|");
const DEFAULT_LAYOUT=gridLayoutKey(DEFAULT_GRID_SLOTS);
export function gridFamilyDivisions(slots){
  const result=Array.from({length:FAMILY_PRESETS.length},()=>({}));
  slots.forEach((code,i)=>{const preset=gridPreset(code);if(preset)result[preset.index][i+17]=preset.value;});
  return result;
}
export function validStockGridLatch(value){
  if(!value||typeof value!=="object"||![1,2].includes(value.version)||
     Object.keys(value).length!==(value.version===2?4:3)||
     !["version","enabled","pads"].every(k=>Object.hasOwn(value,k))||typeof value.enabled!=="boolean"||!Array.isArray(value.pads)||
     value.pads.length>FAMILY_PRESETS.length||(!value.enabled&&value.pads.length))return false;
  let slots=DEFAULT_GRID_SLOTS;
  if(value.version===2){
    if(!Object.hasOwn(value,"layout")||typeof value.layout!=="string"||value.layout.length>256)return false;
    slots=value.layout.split("|").map(code=>code==="-"?null:code);
    if(!validGridSlots(slots)||gridLayoutKey(slots)!==value.layout)return false;
  }
  const seen=new Set();
  for(const pad of value.pads){
    const preset=Number.isInteger(pad)&&pad>=17&&pad<=32?gridPreset(slots[pad-17]):null;
    if(!preset||seen.has(preset.family))return false;
    seen.add(preset.family);
  }
  return true;
}
export function gridLatchMatchesMap(latch,slots){
  return latch.version===1?gridLayoutKey(slots)===DEFAULT_LAYOUT:latch.layout===gridLayoutKey(slots);
}
export function gridLatchSnapshot(slots,enabled,pads){
  const layout=gridLayoutKey(slots);
  return layout===DEFAULT_LAYOUT?{version:1,enabled,pads}:{version:2,enabled,pads,layout};
}

export class GridPerformance {
  latch=false;
  heldPads=[];
  latchedPad=null;
  overrides=new Map();
  editedHolds=new Set();
  parameterOverrides=new Map();
  constructor(publish,divisions=GATER_DIVISIONS,defaultPad=GATER_PAD,parameters={},publishParameters=()=>{}){
    this.publish=publish;this.divisions=divisions;this.defaultPad=defaultPad;
    this.parameters=parameters;this.publishParameters=publishParameters;
    this.dynamicDefaults=Object.values(parameters).some(spec=>typeof spec.default==="function");
  }
  get activePad(){return this.heldPads.at(-1)??this.latchedPad;}
  get active(){return this.activePad!==null;}
  get activeDivision(){return this.overrides.get(this.activePad)??this.divisions[this.activePad]??4;}
  get activeParameters(){
    const variant=this.divisions[this.activePad];
    const defaults=Object.fromEntries(Object.entries(this.parameters).map(([key,spec])=>[key,typeof spec.default==="function"?spec.default(variant):spec.default]));
    return {...defaults,...this.parameterOverrides.get(this.activePad)};
  }
  get held(){return this.heldPads.length>0;}
  get latched(){return this.latchedPad!==null;}
  isHeld(pad){return this.heldPads.includes(pad);}
  update(change){
    const previous=this.activePad,previousDivision=this.activeDivision,previousParams=this.activeParameters;
    change();
    for(const pad of this.overrides.keys())if(pad!==this.latchedPad&&!this.isHeld(pad))this.overrides.delete(pad);
    for(const pad of this.parameterOverrides.keys())if(pad!==this.latchedPad&&!this.isHeld(pad))this.parameterOverrides.delete(pad);
    for(const pad of this.editedHolds)if(!this.isHeld(pad))this.editedHolds.delete(pad);
    if(previous!==this.activePad||previousDivision!==this.activeDivision)this.publish(this.active,this.activeDivision);
    const params=this.activeParameters;
    if(this.dynamicDefaults&&previous!==this.activePad||Object.keys(params).some(key=>params[key]!==previousParams[key]))this.publishParameters(params);
  }
  editDivision(pad,division){
    if(pad===null||pad!==this.activePad||!Number.isFinite(division)||division<=0||division===this.activeDivision)return;
    this.update(()=>{this.overrides.set(pad,division);if(this.isHeld(pad))this.editedHolds.add(pad);});
  }
  editParameter(pad,key,value){
    const spec=Object.hasOwn(this.parameters,key)?this.parameters[key]:null;
    if(pad===null||pad!==this.activePad||!spec||!Number.isInteger(value)||value<spec.min||value>spec.max||value===this.activeParameters[key])return;
    this.update(()=>{
      this.parameterOverrides.set(pad,{...this.parameterOverrides.get(pad),[key]:value});
      if(this.isHeld(pad))this.editedHolds.add(pad);
    });
  }
  press(pad=this.defaultPad){
    if(!this.divisions[pad]||this.isHeld(pad))return;
    this.update(()=>{this.heldPads.push(pad);});
  }
  release(cancelled=false,pad=this.defaultPad){
    if(!this.isHeld(pad))return;
    this.update(()=>{
      const wasActive=this.activePad===pad;
      this.heldPads=this.heldPads.filter(p=>p!==pad);
      // A superseded release must not replace the active choice. Another
      // held variant resumes first; only an active last release can latch.
      if(this.latch&&!cancelled&&wasActive&&!this.held)
        this.latchedPad=this.latchedPad===pad&&!this.editedHolds.has(pad)?null:pad;
    });
  }
  toggleLatch(cancelHeld=false){
    this.update(()=>{
      if(cancelHeld)this.heldPads=[];
      this.latch=!this.latch;
      if(!this.latch)this.latchedPad=null;
    });
  }
  cancelHolds(){this.update(()=>{this.heldPads=[];});}
  restoreLatch(enabled,pad=null){
    this.update(()=>{this.heldPads=[];this.overrides.clear();this.parameterOverrides.clear();this.editedHolds.clear();this.latch=enabled;this.latchedPad=enabled&&this.divisions[pad]?pad:null;});
  }
  reset(){
    this.update(()=>{this.heldPads=[];this.latchedPad=null;this.latch=false;this.overrides.clear();this.parameterOverrides.clear();this.editedHolds.clear();});
  }
}
