import {sliceCounts,sliceFrameRange} from "./rhythm-slices.js";
import {WtsTapeInsert, defaultTape} from "./wts-tape.js";
import {WtsUnisonInsert,defaultWtsUnison} from "./wts-unison.js";
import {Chorus} from "./chorus.js";
import {FxRack} from "./fx-rack.js";
import {sampleTuneRate,setOneShotSlope} from "./rhythm-macros.js";
import {RhythmMixer} from "./rhythm-mixer.js";
import {connectOrgan, defaultOrgan} from "./organ.js";
import {Jacquard,defaultScan} from "./jacquard.js";
// Original demonstration voices. Signal flow matches the two virtual cables.
export class AudioRig {
  constructor({stockSampleTuning=()=>false,sideChainSourceActive=()=>true,stockBeatMatchRate=()=>undefined}={}){
    this.stockSampleTuning=stockSampleTuning;
    this.stockBeatMatchRate=stockBeatMatchRate;
    this.sideChainSourceActive=sideChainSourceActive;
  }
  voices = new Map();
  scheduled = new Set();
  liveDrumReleases = new WeakMap();
  chokeVoices = new Map();
  sideChainCancellations = new WeakMap();
  reversedDrums = new WeakMap();
  rhythmMixer = new RhythmMixer();
  scan = defaultScan;
  engine = "WTS";
  organPatch = defaultOrgan;
  fxRack = new FxRack();
  async enable(needOrgan=false){
    if(!this.ctx){
      const c=this.ctx=new AudioContext();
      this.output=c.createGain();this.filter=c.createBiquadFilter();
      this.input=c.createGain();this.input.connect(this.filter);
      this.fxMid=c.createGain();this.fxMid.connect(this.input);
      this.chorus=new Chorus(c,this.fxMid);
      this.wtsTape=new WtsTapeInsert(c,this.chorus.input);
      this.wtsUnison=new WtsUnisonInsert(c,this.wtsTape.input);
      this.wtsUnison.set(this.wtsUnisonPatch??defaultWtsUnison,true);
      this.jacquard=new Jacquard(c,this.wtsUnison.layers,this.scan);
      if(this.chorusSettings)this.chorus.set(this.chorusSettings);
      else this.applyFxRack();
      this.output.connect(c.destination);
      this.ready=Promise.all([
        c.audioWorklet.addModule("./rhythm-fx.js").then(()=>{
          this.gridFX=new AudioWorkletNode(c,"rhythm-grid-fx",{outputChannelCount:[2]});
          this.filter.connect(this.gridFX);this.gridFX.connect(this.output);
          if(this.gridTempo){this.gridFX.port.postMessage({bpm:this.gridTempo});this.lastTempo=this.gridTempo;}
          if(this.effectCC)this.gridFX.port.postMessage({cc:this.effectCC,value:1});
          if(this.performanceGater)this.gridFX.port.postMessage({performanceGater:true,gaterDivision:this.gaterDivision??4});
          if(this.performanceBeatRepeat){
            this.gridFX.port.postMessage({performanceBeatRepeat:true,repeatDivision:this.repeatDivision??4});
            this.gridFX.port.postMessage({repeatMix:this.repeatMix??100});
          }
          if(this.performanceReverser)this.gridFX.port.postMessage({performanceReverser:true,reverserDivision:this.reverserDivision??1});
          if(this.performanceVinyl){
            this.gridFX.port.postMessage({performanceVinyl:true,vinylVariant:this.vinylVariant??1});
            if(this.vinylParameters)this.gridFX.port.postMessage({vinylParameters:this.vinylParameters});
          }
          if(this.performancePhaser){
            this.gridFX.port.postMessage({performancePhaser:true,phaserVariant:this.phaserVariant??1});
            if(this.phaserParameters)this.gridFX.port.postMessage({phaserParameters:this.phaserParameters});
          }
          if(this.performanceDigitise){
            this.gridFX.port.postMessage({performanceDigitise:true});
            if(this.digitiseParameters)this.gridFX.port.postMessage({digitiseParameters:this.digitiseParameters});
          }
          if(this.performanceAutoFilter){
            this.gridFX.port.postMessage({performanceAutoFilter:true});
            if(this.autoFilterParameters)this.gridFX.port.postMessage({autoFilterParameters:this.autoFilterParameters});
          }
        }),
        c.audioWorklet.addModule("./tape-worklet.js").then(()=>{
          const node=new AudioWorkletNode(c,"buddy-tape",{
            outputChannelCount:[2], parameterData:this.fxRack.audioSettings().tape,
          });
          node.connect(this.input);
          this.fxMid.connect(node);
          this.fxMid.disconnect(this.input);
          this.tapeNode=node;
          this.applyFxRack();
        }).catch(error=>{
          // The direct route is already wired. If tape setup failed after
          // insertion, restore that route before allowing playback to start.
          if(this.tapeNode){
            this.fxMid.connect(this.input);
            this.fxMid.disconnect(this.tapeNode);
            this.tapeNode.disconnect();
            this.tapeNode=null;
          }
          console.warn("Rack Tape FX unavailable; insert bypassed.",error);
        }),
      ]);
      this.drums=Array.from({length:8},(_,i)=>this.makeDrum(i));
    }
    const running=this.ctx.state==="running"?null:this.ctx.resume();
    const loadOrgan=needOrgan||this.engine==="Organ";
    if(loadOrgan&&!this.organReady){
      this.organReady=connectOrgan(this.ctx,this.chorus.input).then(organ=>{
        this.organ=organ;organ.set(this.organPatch);
      }).catch(error=>{this.organReady=null;throw error;});
    }
    // A restored patch may enable Tape before audio starts. The insert keeps
    // its direct output during worklet load; don't let its failure mute the
    // whole project or change the stored patch.
    const tapeReady=this.tapePatch?.on&&!this.wtsTape.processor
      ? this.wtsTape.set(this.tapePatch).catch(error=>console.warn("WTS Tape FX unavailable; insert bypassed.",error))
      : null;
    await Promise.all([this.ready,running,loadOrgan?this.organReady:null,tapeReady]);
  }
  makeDrum(row){
    const c=this.ctx, n=Math.floor(c.sampleRate*.5), buf=c.createBuffer(1,n,c.sampleRate);
    const data=buf.getChannelData(0);let random=83+row;
    for(let i=0;i<n;i++){
      random=(Math.imul(random,1664525)+1013904223)>>>0;
      const t=i/c.sampleRate,noise=random/2147483648-1;
      const tone=Math.sin(2*Math.PI*([49,176,2800,600,68,310,150,850][row]*t+1.8*(1-Math.exp(-45*t))));
      const mix=[.02,.74,.98,.23,.05,.8,.09,.45][row];
      data[i]=((1-mix)*tone+mix*noise)*Math.exp(-t*[18,32,62,37,13,18,23,20][row]);
    }return buf;
  }
  controlChange(status,cc,value){
    if(status!==0xbf)return;
    this.effectCC=value?cc:0;
    this.gridFX?.port.postMessage({cc,value});
  }
  setGridGater(active,division=4){
    if(!!this.performanceGater===active&&(!active||this.gaterDivision===division))return;
    this.performanceGater=active;this.gaterDivision=division;
    this.gridFX?.port.postMessage({performanceGater:active,gaterDivision:division});
  }
  setGridBeatRepeat(active,division=4){
    if(!!this.performanceBeatRepeat===active&&(!active||this.repeatDivision===division))return;
    this.performanceBeatRepeat=active;this.repeatDivision=division;
    this.gridFX?.port.postMessage({performanceBeatRepeat:active,repeatDivision:division});
  }
  setGridRepeatMix(mix){
    if((this.repeatMix??100)===mix)return;
    this.repeatMix=mix;
    this.gridFX?.port.postMessage({repeatMix:mix});
  }
  setGridReverser(active,division=1){
    if(!!this.performanceReverser===active&&(!active||this.reverserDivision===division))return;
    this.performanceReverser=active;this.reverserDivision=division;
    this.gridFX?.port.postMessage({performanceReverser:active,reverserDivision:division});
  }
  setGridVinyl(active,variant=1){
    if(!!this.performanceVinyl===active&&(!active||this.vinylVariant===variant))return;
    this.performanceVinyl=active;this.vinylVariant=variant;this.vinylParameters={wobble:variant===2?80:25,crackle:variant===2?100:25,hiss:variant===2?90:20,filter:variant===2?70:30};
    this.gridFX?.port.postMessage({performanceVinyl:active,vinylVariant:variant});
  }
  setGridVinylParameters(params){
    const old=this.vinylParameters??{wobble:25,crackle:25,hiss:20,filter:30};
    if(Object.keys(params).every(key=>old[key]===params[key]))return;
    this.vinylParameters={...params};
    this.gridFX?.port.postMessage({vinylParameters:this.vinylParameters});
  }
  setGridPhaser(active,variant=1){
    if(!!this.performancePhaser===active&&(!active||this.phaserVariant===variant))return;
    this.performancePhaser=active;this.phaserVariant=variant;this.phaserParameters={rate:3,depth:variant===2?80:45,feedback:variant===2?20:0,centre:60};
    this.gridFX?.port.postMessage({performancePhaser:active,phaserVariant:variant});
  }
  setGridPhaserParameters(params){
    const old=this.phaserParameters??{rate:3,depth:45,feedback:0,centre:60};
    if(Object.keys(params).every(key=>old[key]===params[key]))return;
    this.phaserParameters={...params};
    this.gridFX?.port.postMessage({phaserParameters:this.phaserParameters});
  }
  setGridDigitise(active){
    if(!!this.performanceDigitise===active)return;
    this.performanceDigitise=active;
    this.gridFX?.port.postMessage({performanceDigitise:active});
  }
  setGridDigitiseParameters(params){
    const old=this.digitiseParameters??{sampleReduction:50,bitcrush:50};
    if(old.sampleReduction===params.sampleReduction&&old.bitcrush===params.bitcrush)return;
    this.digitiseParameters={...params};
    this.gridFX?.port.postMessage({digitiseParameters:this.digitiseParameters});
  }
  setGridAutoFilter(active){
    if(!!this.performanceAutoFilter===active)return;
    this.performanceAutoFilter=active;
    this.gridFX?.port.postMessage({performanceAutoFilter:active});
  }
  setGridAutoFilterParameters(params){
    const old=this.autoFilterParameters??{rate:4,shape:0,depth:40,type:0,frequency:80,resonance:63};
    if(Object.keys(params).every(key=>old[key]===params[key]))return;
    this.autoFilterParameters={...params};
    this.gridFX?.port.postMessage({autoFilterParameters:this.autoFilterParameters});
  }
  resetGridRepeatHistory(){
    this.performanceBeatRepeat=false;this.repeatMix=100;this.performanceReverser=false;this.performanceVinyl=false;this.vinylParameters=null;this.performanceDigitise=false;this.digitiseParameters=null;this.performanceAutoFilter=false;this.autoFilterParameters=null;
    this.gridFX?.port.postMessage({repeatHistoryReset:true});
  }
  setChorus(settings){this.chorusSettings=settings;this.chorus?.set(settings);}
  setWtsTape(patch=defaultTape){this.tapePatch=patch;return this.wtsTape?.set(patch);}
  setWtsEchoThrow(held){this.wtsTape?.echoThrow(held);}
  setWtsTapeDrag(held){this.jacquard?.setTapeDrag(held);}
  setWtsUnison(patch=defaultWtsUnison){this.wtsUnisonPatch=patch;this.wtsUnison?.set(patch);}
  applyFxRack(){
    const {chorus,tape}=this.fxRack.audioSettings();
    this.chorus?.set(chorus);
    if(this.tapeNode&&this.ctx){
      const t=this.ctx.currentTime;
      for(const [k,v] of Object.entries(tape)){
        this.tapeNode.parameters.get(k)?.setTargetAtTime(v,t,.012);
      }
    }
  }
  setFxRack(fn){
    if(typeof fn==="function")fn(this.fxRack);
    this.chorusSettings=null;
    this.applyFxRack();
    return this.fxRack;
  }
  setScan(scan){this.scan=scan;this.jacquard?.setScan(scan);}
  setOrgan(patch){this.organPatch=patch;this.organ?.set(patch);}
  tempo(bpm){
    this.rhythmMixer.tempo(bpm);this.gridTempo=bpm;
    if(this.gridFX&&this.lastTempo!==bpm){this.gridFX.port.postMessage({bpm});this.lastTempo=bpm;}
  }
  master(vol,filt,line){
    if(!this.ctx)return;
    const t=this.ctx.currentTime, value=filt;
    this.filter.type=value>0?"highpass":"lowpass";
    // Centre is dry (STK-05): Web Audio defines a lowpass at Nyquist as unity gain.
    const hz=value>0?35*2**(value/9):value<0?19000*2**(value/10):this.ctx.sampleRate/2;
    this.filter.frequency.setTargetAtTime(hz,t,.012);
    this.filter.Q.value=.6;
    this.output.gain.setTargetAtTime(vol/100*.65,t,.012);
    this.input.gain.setTargetAtTime(line?.44:0,t,.008);
  }
  setRhythmMix(lane,mix){this.rhythmMixer.set(lane,mix);}
  scheduleRhythmMix(lane,mix,at,options){if(this.ctx)this.rhythmMixer.automate(this.ctx,this.filter,lane,mix,at,options);}
  resetRhythmMixAutomation(){this.rhythmMixer.resetAutomation();}
  setRhythmDelayPreset(preset){this.rhythmMixer.setDelayPreset(preset);}
  setRhythmReverbPreset(preset){this.rhythmMixer.setReverbPreset(preset);}
  setRhythmSends(lane,sends){this.rhythmMixer.setSends(lane,sends);}
  setRhythmSideChain(lane,settings){this.rhythmMixer.setSideChain(lane,settings);}
  resetRhythmSends(){this.rhythmMixer.resetSends();}
  reverseDrum(buffer){
    let reversed=this.reversedDrums.get(buffer);
    if(!reversed){
      reversed=this.ctx.createBuffer(buffer.numberOfChannels,buffer.length,buffer.sampleRate);
      for(let channel=0;channel<buffer.numberOfChannels;channel++)
        reversed.copyToChannel(buffer.getChannelData(channel).slice().reverse(),channel);
      this.reversedDrums.set(buffer,reversed);
    }
    return reversed;
  }
  // Sequencer and repeat lookahead can enqueue later attacks before a live hit.
  // Use a separate gain for Choke so we never replace a shorter source Gate.
  updateChoke(now){
    const voices=[...this.chokeVoices.values()].sort((a,b)=>a.at-b.at);
    let cut=Infinity;
    for(let i=voices.length-1;i>=0;i--){
      const voice=voices[i],next=voices[i+1];
      // Chase the next different lane, not another hit/repeat on this lane.
      if(next&&next.lane!==voice.lane)cut=next.at;
      if(voice.cut<=now||cut===voice.cut)continue; // Never revive a voice after its choke.
      const gain=voice.output.gain;
      gain.cancelScheduledValues(now);
      gain.setValueAtTime(1,now);
      if(Number.isFinite(cut))gain.setValueAtTime(0,Math.max(now,cut));
      voice.cut=cut;
    }
  }
  cancelDrum(source){
    if(!source)return;
    this.sideChainCancellations.get(source)?.();
    this.sideChainCancellations.delete(source);
    const voice=this.chokeVoices.get(source),now=this.ctx.currentTime;
    if(voice&&voice.at>now){
      this.chokeVoices.delete(source);
      this.updateChoke(now);
    }
    source.stop();
  }
  releaseLiveDrum(source){
    const release=this.liveDrumReleases.get(source);
    if(!release)return;
    this.liveDrumReleases.delete(source);release();
  }
  drum(sound,velocity,at,m,lane,playback){
    const c=this.ctx,stock=this.stockSampleTuning();
    const preview=stock&&lane!==undefined&&playback?.previewMix?this.rhythmMixer.previewInput(c,this.filter,lane,playback.previewMix):null;
    const output=preview?.input??(lane===undefined?this.filter:this.rhythmMixer.input(c,this.filter,lane));
    const src=c.createBufferSource(),g=c.createGain(),hp=c.createBiquadFilter(),lp=c.createBiquadFilter();
    const buffer=this.drums[sound],reverse=playback?.reverse===true;
    src.buffer=reverse?this.reverseDrum(buffer):buffer;
    const tune=(stock&&!playback?.automatedTune?this.stockBeatMatchRate(lane,sound):undefined)??sampleTuneRate(m[0],stock);
    const pitch=playback?.semitones;
    src.playbackRate.value=stock&&Number.isInteger(pitch)
      ?Math.min(8,Math.max(1/8,tune*2**(pitch/12))):tune;
    const start=m[1]/128*buffer.duration;
    let duration=(buffer.duration-start)*(m[2]+1)/128;
    // In the mirrored buffer, start at the end of the same source window.
    let offset=reverse?Math.max(0,buffer.duration-start-duration):start;
    const slice=playback?.slice;
    if(stock&&slice&&sliceCounts.includes(slice.count)&&Number.isInteger(slice.index)&&
       slice.index>=0&&slice.index<slice.count){
      // Adjacent slices share the same frame boundary, even on odd-length samples.
      const [from,to]=sliceFrameRange(buffer.length,slice);
      duration=(to-from)/buffer.sampleRate;
      offset=(reverse?buffer.length-to:from)/buffer.sampleRate;
    }
    hp.type="highpass";hp.frequency.value=25*2**(m[5]/17);hp.Q.value=.6;
    lp.type="lowpass";lp.frequency.value=120*2**(m[6]/17);lp.Q.value=.6+5*m[7]/127;
    const level=velocity/127*.6;
    const naturalSeconds=duration/src.playbackRate.value;
    const gate=playback?.gateSeconds;
    const loop=playback?.mode==="loop";
    const held=stock&&playback?.liveHold===true&&(loop||playback?.mode==="gated");
    const stops=!held&&gate>0&&(loop||(playback?.mode==="gated"&&gate<naturalSeconds));
    const release=stops||held?c.createGain():null;
    // A live loop sustains until release; its attack is still based on one
    // audible sample span. The separate gain avoids a click at note-off.
    setOneShotSlope(g.gain,held&&loop?Math.max(64,m[3]):m[3],level,at,stops?gate:naturalSeconds);
    if(stops){
      release.gain.setValueAtTime(1,at+Math.max(0,gate-.004));
      release.gain.linearRampToValueAtTime(0,at+gate);
    }
    const shaper=c.createWaveShaper();if(m[4]){const drive=1+m[4]/12;shaper.curve=Float32Array.from({length:129},(_,i)=>Math.tanh(drive*(i/64-1))/Math.tanh(drive));}
    src.connect(shaper);shaper.connect(hp);hp.connect(lp);lp.connect(g);
    const choke=playback?.choke===true&&lane!==undefined&&this.stockSampleTuning()?c.createGain():null;
    if(release)g.connect(release);
    (release??g).connect(choke??output);
    choke?.connect(output);
    this.scheduled.add(src);
    src.onended=()=>{
      this.scheduled.delete(src);this.chokeVoices.delete(src);this.liveDrumReleases.delete(src);
      for(const node of [src,shaper,hp,lp,g,release,choke])node?.disconnect();
      preview?.dispose();
    };
    if(loop&&(stops||held)){
      src.loop=true;src.loopStart=offset;src.loopEnd=offset+duration;
      src.start(at,offset);
    }else src.start(at,offset,duration);
    if(stops)src.stop(at+gate);
    if(held)this.liveDrumReleases.set(src,()=>{
      const now=Math.max(at,c.currentTime),end=now+.004;
      release.gain.setValueAtTime(1,now);
      release.gain.linearRampToValueAtTime(0,end);
      src.stop(end);
    });
    if(lane!==undefined&&this.stockSampleTuning()&&this.sideChainSourceActive(lane)){
      const cancel=this.rhythmMixer.triggerSideChain(c,this.filter,lane,at);
      if(cancel)this.sideChainCancellations.set(src,cancel);
    }
    if(choke){
      const now=c.currentTime;
      this.chokeVoices.set(src,{lane,at:Math.max(at,now),output:choke,cut:Infinity});
      this.updateChoke(now);
    }
    return src;
  }
  note(id,note,velocity=127){
    const synth=this.engine==="Organ"?this.organ:this.jacquard;
    this.release(id);if(synth)this.voices.set(id,synth.start(note,velocity));
  }
  release(id){
    const release=this.voices.get(id);if(!release)return;this.voices.delete(id);release();
  }
  stopDrums(){
    this.chokeVoices.clear();this.sideChainCancellations=new WeakMap();this.liveDrumReleases=new WeakMap();
    this.rhythmMixer.resetSideChains();
    for(const source of this.scheduled)source.stop();
  }
}
