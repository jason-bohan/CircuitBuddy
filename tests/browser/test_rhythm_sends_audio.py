"""Opt-in Chromium PCM proof for the shared wet-only Rhythm returns."""
import os
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class QuietServer(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_SENDS_TEST") == "1", "opt-in Chromium PCM test")
class TestRhythmSendsAudio(unittest.TestCase):
    def test_actual_dry_isolation_effect_timing_and_master_worklet(self):
        from playwright.sync_api import sync_playwright

        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None, args=["--mute-audio"],
                ) as browser:
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/audio.js")
                    results = page.evaluate("""async () => {
                      const {AudioRig} = await import('/audio.js');
                      const rate=48000, vars=[64,0,127,64,0,0,127,0];
                      // Offline rendering can outrun a MessagePort dispatch. Initialize
                      // through the real worklet's message handler before the first block.
                      // Filtering, processing, and gate timing are otherwise unmodified.
                      const source=await (await fetch('/rhythm-fx.js')).text();
                      const registered='registerProcessor("rhythm-grid-fx",RhythmGridFX);';
                      if(!source.includes(registered))throw Error("Grid FX registration moved");
                      const worklet=URL.createObjectURL(new Blob([source.replace(registered,`
                        registerProcessor("rhythm-grid-fx", class extends RhythmGridFX {
                          constructor({processorOptions}) {
                            super();
                            this.port.onmessage({data:{bpm:processorOptions.tempo}});
                            this.port.onmessage({data:{performanceGater:processorOptions.gate}});
                          }
                        });
                      `)],{type:'application/javascript'}));
                      async function render({send, tempo=120, gate=false, grid=false, old=false, silent=false}={}) {
                        const ctx=new OfflineAudioContext(2,rate,rate);
                        const rig=new AudioRig();
                        rig.ctx=ctx;rig.filter=ctx.createBiquadFilter();
                        rig.filter.frequency.value=11000;
                        if (grid) {
                          await ctx.audioWorklet.addModule(worklet);
                          rig.gridFX=new AudioWorkletNode(ctx,'rhythm-grid-fx',{
                            outputChannelCount:[2], processorOptions:{gate,tempo},
                          });
                          rig.filter.connect(rig.gridFX).connect(ctx.destination);
                        } else {
                          rig.filter.connect(ctx.destination);
                        }
                        rig.tempo(tempo);
                        const sample=ctx.createBuffer(1,576,rate), data=sample.getChannelData(0);
                        for(let i=0;i<data.length;i++) {
                          const t=i/data.length;data[i]=.6*Math.sin(i*2*Math.PI*750/rate)*Math.sin(Math.PI*t)**2;
                        }
                        rig.drums=[sample];
                        rig.setRhythmMix(0,{pan:-1,...(silent?{volume:0}:{})});
                        rig.setRhythmMix(1,{pan:1});
                        if(send)rig.setRhythmSends(0,send);
                        rig.drum(0,127,.095,vars,old?undefined:0);
                        if(!grid)rig.drum(0,127,.185,vars,1);
                        return ctx.startRendering().then(b=>[b.getChannelData(0),b.getChannelData(1)]);
                      }
                      const [dry,zero,delay,half,slow,room,both,old,oldSend,silent,master,gate,masterRoom,gateRoom]=await Promise.all([
                        render(),render({send:{delay:0,reverb:0}}),render({send:{delay:127}}),
                        render({send:{delay:64}}),render({send:{delay:127},tempo:60}),
                        render({send:{reverb:127}}),render({send:{delay:127,reverb:127}}),
                        render({old:true}),render({old:true,send:{delay:127,reverb:127}}),
                        render({silent:true,send:{delay:127,reverb:127}}),
                        render({send:{delay:127},grid:true}),render({send:{delay:127},grid:true,gate:true}),
                        render({send:{reverb:127},grid:true}),render({send:{reverb:127},grid:true,gate:true}),
                      ]);
                      URL.revokeObjectURL(worklet);
                      function rms(x,start,end,y) {
                        let sum=0;
                        start=Math.round(start*rate);end=Math.round(end*rate);
                        for(let i=start;i<end;i++)sum+=(x[i]-(y?.[i]||0))**2;
                        return Math.sqrt(sum/(end-start));
                      }
                      function maxDiff(a,b,c=null,d=null) {
                        let diff=0;
                        for(let i=0;i<a.length;i++)diff=Math.max(diff,Math.abs(a[i]-b[i]-(c?.[i]||0)+(d?.[i]||0)));
                        return diff;
                      }
                      return {
                        dryLevel:rms(dry[0],.095,.110),
                        otherLaneLevel:rms(dry[1],.185,.200),
                        zero:Math.max(...zero.map((a,i)=>maxDiff(a,dry[i]))),
                        direct:Math.max(...old.map((a,i)=>maxDiff(a,oldSend[i]))),
                        untouched:Math.max(...[delay,room,both].map(x=>maxDiff(x[1],dry[1]))),
                        noSendBeforeEcho:rms(delay[0],.095,.260,dry[0]),
                        echo:rms(delay[0],.343,.365,dry[0]),
                        feedback:rms(delay[0],.593,.615,dry[0]),
                        halfEcho:rms(half[0],.343,.365,dry[0]),
                        slowBefore:rms(slow[0],.343,.365,dry[0]),
                        slowEcho:rms(slow[0],.593,.615,dry[0]),
                        roomEarly:rms(room[0],.108,.190,dry[0]),
                        roomLate:rms(room[0],.25,.44,dry[0]),
                        both:Math.max(...both.map((a,i)=>maxDiff(a,delay[i],room[i],dry[i]))),
                        muted:rms(silent[0],.09,.9),
                        masterEcho:rms(master[0],.343,.365),
                        gateEcho:rms(gate[0],.343,.365),
                        masterRoom:rms(masterRoom[0],.108,.122),
                        gateRoom:rms(gateRoom[0],.108,.122),
                      };
                    }""")
            finally:
                server.shutdown()
                thread.join(timeout=2)

        info = str(results)
        self.assertGreater(results["dryLevel"], 0.05, info)
        self.assertGreater(results["otherLaneLevel"], 0.05, info)
        for name in ("zero", "direct", "untouched", "noSendBeforeEcho", "slowBefore", "both", "muted", "gateEcho", "gateRoom"):
            self.assertLess(results[name], 1e-6, (name, info))
        self.assertGreater(results["echo"], 0.02, info)
        self.assertGreater(results["feedback"], results["echo"] * 0.15, info)
        self.assertLess(results["feedback"], results["echo"] * 0.38, info)
        self.assertAlmostEqual(results["halfEcho"] / results["echo"], 64 / 127, places=5, msg=info)
        self.assertAlmostEqual(results["slowEcho"], results["echo"], places=5, msg=info)
        self.assertGreater(results["roomEarly"], 0.001, info)
        self.assertGreater(results["roomLate"], 0, info)
        self.assertLess(results["roomLate"], results["roomEarly"] * 0.3, info)
        self.assertGreater(results["masterEcho"], 0.02, info)
        self.assertGreater(results["masterRoom"], 0.01, info)

    def test_grid_gater_default_rates_on_real_worklet(self):
        from playwright.sync_api import sync_playwright

        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None, args=["--mute-audio"],
                ) as browser:
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/audio.js")
                    results = page.evaluate("""async () => {
                      const source=await (await fetch('/rhythm-fx.js')).text();
                      const registered='registerProcessor("rhythm-grid-fx",RhythmGridFX);';
                      if(!source.includes(registered))throw Error('Grid FX registration moved');
                      const url=URL.createObjectURL(new Blob([source.replace(registered,`
                        registerProcessor("rhythm-grid-fx", class extends RhythmGridFX {
                          constructor({processorOptions}) {
                            super();
                            this.port.onmessage({data:{bpm:120}});
                            this.port.onmessage({data:{performanceGater:true,gaterDivision:processorOptions.division}});
                          }
                        });
                      `)],{type:'application/javascript'}));
                      const results=[];
                      for(const division of [1,2,4,8]){
                        const rate=48000,period=24000/division,frames=2*period+128;
                        const ctx=new OfflineAudioContext(2,frames,rate);
                        await ctx.audioWorklet.addModule(url);
                        const gate=new AudioWorkletNode(ctx,'rhythm-grid-fx',{outputChannelCount:[2],processorOptions:{division}});
                        const steady=ctx.createBuffer(2,frames,rate);
                        steady.getChannelData(0).fill(.5);steady.getChannelData(1).fill(-.5);
                        const input=ctx.createBufferSource();input.buffer=steady;
                        input.connect(gate).connect(ctx.destination);input.start();
                        const output=await ctx.startRendering();
                        const framesToCheck=[0, Math.floor(period*.75),period+64,Math.floor(period*1.75),period*2+64];
                        results.push([division,...framesToCheck.map(i=>[output.getChannelData(0)[i],output.getChannelData(1)[i]])]);
                      }
                      URL.revokeObjectURL(url);return results;
                    }""")
                    for division, *values in results:
                        self.assertEqual(values, [[.5,-.5],[0,0],[.5,-.5],[0,0],[.5,-.5]], f"division {division}")
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_grid_beat_repeat_captures_stereo_and_survives_ring_wrap(self):
        from playwright.sync_api import sync_playwright
        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None, args=["--mute-audio"],
                ) as browser:
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/audio.js")
                    results = page.evaluate("""async () => {
                      const source=await (await fetch('/rhythm-fx.js')).text();
                      const registered='registerProcessor("rhythm-grid-fx",RhythmGridFX);';
                      if(!source.includes(registered))throw Error('Grid FX registration moved');
                      const url=URL.createObjectURL(new Blob([source.replace(registered,`
                        registerProcessor("rhythm-grid-fx", class extends RhythmGridFX {
                          constructor({processorOptions}) {
                            super();this.options=processorOptions;
                            this.port.onmessage({data:{bpm:120}});
                          }
                          process(inputs,outputs) {
                            for(const [at,data] of this.options.events)
                              if(this.frame===at)this.port.onmessage({data});
                            return super.process(inputs,outputs);
                          }
                        });
                      `)],{type:'application/javascript'}));
                      const rate=48000, onset=24576, release=155648, frames=release+256;
                      const data=Array.from({length:2},(_,ch)=>{
                        let n=42+ch;
                        return Float32Array.from({length:frames},()=>{
                          n=(Math.imul(n,1664525)+1013904223)>>>0;
                          return n/2147483648-1;
                        });
                      });
                      async function run(events,n=frames){
                        const ctx=new OfflineAudioContext(2,n,rate);
                        await ctx.audioWorklet.addModule(url);
                        const node=new AudioWorkletNode(ctx,'rhythm-grid-fx',{outputChannelCount:[2],processorOptions:{events}});
                        const pcm=ctx.createBuffer(2,n,rate);
                        data.forEach((samples,ch)=>pcm.copyToChannel(samples.slice(0,n),ch));
                        const input=ctx.createBufferSource();input.buffer=pcm;
                        input.connect(node).connect(ctx.destination);input.start();return ctx.startRendering();
                      }
                      const repeat=(on,division=4)=>({performanceBeatRepeat:on,repeatDivision:division});
                      const check=(out,first,last,expected)=>{
                        let peak=0;
                        for(let ch=0;ch<2;ch++)for(let i=first;i<last;i++)
                          peak=Math.max(peak,Math.abs(out.getChannelData(ch)[i]-expected(ch,i)));
                        return peak;
                      };
                      const records=[];
                      for(const division of [1,2,4,8,3,6]){
                        const period=Math.round(24000/division);
                        const out=await run([[onset,repeat(true,division)],[release,repeat(false)]]);
                        records.push({division,before:check(out,0,onset,(ch,i)=>data[ch][i]),
                          captured:check(out,onset,release,(ch,i)=>data[ch][onset-period+(i-onset)%period]),
                          released:check(out,release,frames,(ch,i)=>data[ch][i])});
                      }
                      // One repeat clip and the independent Gater can coexist; neither
                      // restarting its sibling nor replacing the original captured clip.
                      const period=12000, gateOn=32768, gateOff=45056;
                      const out=await run([[onset,repeat(true,2)],
                        [gateOn,{performanceGater:true,gaterDivision:4}],
                        [gateOff,{performanceGater:false}],[release,repeat(false)]]);
                      const repeated=(ch,i)=>data[ch][onset-period+(i-onset)%period];
                      const gap=check(out,gateOn+4000,gateOn+5000,()=>0);
                      const afterGate=check(out,gateOff,release,repeated);
                      // Switch the repeat rate while the independent Gater is already
                      // in its gap: neither its phase nor its on/off state may restart.
                      const change=28672, releaseBeat=32768, gateEnd=36864;
                      const switched=await run([[onset,repeat(true,2)],[onset,{performanceGater:true,gaterDivision:4}],
                        [change,repeat(true,8)],[releaseBeat,repeat(false)],[gateEnd,{performanceGater:false}]]);
                      const gateSurvivedRateChange=check(switched,change,change+512,()=>0);
                      const newRate=check(switched,30688,30784,(ch,i)=>data[ch][change-3000+(i-change)%3000]);
                      const gateSurvivedRepeatRelease=check(switched,34560,34688,()=>0);
                      const dryAfterBoth=check(switched,gateEnd,frames,(ch,i)=>data[ch][i]);
                      // An early hold waits for enough real input instead of exposing zeros.
                      const early=await run([[128,repeat(true,1)],[32768,repeat(false)]],33024);
                      const earlyDry=check(early,0,24000,(ch,i)=>data[ch][i]);
                      const earlyRepeat=check(early,24000,32768,(ch,i)=>data[ch][i-24000]);
                      // New project: the old project's frozen clip is no longer
                      // eligible, even if the worklet itself never reinitializes.
                      const resetAt=32768, nextPress=32896, nextReady=resetAt+24000;
                      const next=await run([[onset,repeat(true,1)],[resetAt,{repeatHistoryReset:true}],
                        [nextPress,repeat(true,1)],[65536,repeat(false)]],65792);
                      const resetDry=check(next,resetAt,nextReady,(ch,i)=>data[ch][i]);
                      const newCapture=check(next,nextReady,65536,(ch,i)=>data[ch][resetAt+(i-nextReady)%24000]);
                      URL.revokeObjectURL(url);
                      return {records,gap,afterGate,gateSurvivedRateChange,newRate,gateSurvivedRepeatRelease,dryAfterBoth,earlyDry,earlyRepeat,resetDry,newCapture};
                    }""")
                    for row in results["records"]:
                        for key in ("before","captured","released"):
                            self.assertLess(row[key], 1e-6, (key,row))
                    for key in ("gap","afterGate","gateSurvivedRateChange","newRate","gateSurvivedRepeatRelease","dryAfterBoth","earlyDry","earlyRepeat","resetDry","newCapture"):
                        self.assertLess(results[key], 1e-6, results)
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_grid_vinyl_distinct_wobble_noise_bandwidth_and_independent_families(self):
        from playwright.sync_api import sync_playwright
        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None, args=["--mute-audio"],
                ) as browser:
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/audio.js")
                    result = page.evaluate("""async () => {
                      const source=await (await fetch('/rhythm-fx.js')).text();
                      const registered='registerProcessor("rhythm-grid-fx",RhythmGridFX);';
                      if(!source.includes(registered))throw Error('Grid FX registration moved');
                      const url=URL.createObjectURL(new Blob([source.replace(registered,`
                        registerProcessor("rhythm-grid-fx", class extends RhythmGridFX {
                          constructor({processorOptions}) {
                            super();this.events=processorOptions.events;
                            this.port.onmessage({data:{bpm:120}});
                          }
                          process(inputs,outputs) {
                            for(const [at,data] of this.events)
                              if(this.frame===at)this.port.onmessage({data});
                            return super.process(inputs,outputs);
                          }
                        });
                      `)],{type:'application/javascript'}));
                      const rate=48000,n=131072;
                      const vinyl=(on,variant=1)=>({performanceVinyl:on,vinylVariant:variant});
                      async function render(events,freq=0,custom=null){
                        const ctx=new OfflineAudioContext(2,n,rate);
                        await ctx.audioWorklet.addModule(url);
                        const fx=new AudioWorkletNode(ctx,'rhythm-grid-fx',{outputChannelCount:[2],processorOptions:{events}});
                        const pcm=ctx.createBuffer(2,n,rate);
                        for(let ch=0;ch<2;ch++){
                          const samples=Float32Array.from({length:n},(_,i)=>custom?custom(ch,i):
                            freq?.4*Math.sin(2*Math.PI*freq*i/rate+ch*.6):0);
                          pcm.copyToChannel(samples,ch);
                        }
                        const input=ctx.createBufferSource();input.buffer=pcm;
                        input.connect(fx).connect(ctx.destination);input.start();return ctx.startRendering();
                      }
                      const rms=(buf,ch=0,first=4096,last=n)=>{
                        const x=buf.getChannelData(ch);let sum=0;
                        for(let i=first;i<last;i++)sum+=x[i]*x[i];
                        return Math.sqrt(sum/(last-first));
                      };
                      const peak=(buf,ch=0)=>{
                        let max=0;for(const x of buf.getChannelData(ch))max=Math.max(max,Math.abs(x));return max;
                      };
                      function compare(a,b,first,last){
                        let max=0;
                        for(let ch=0;ch<2;ch++)for(let i=first;i<last;i++)
                          max=Math.max(max,Math.abs(a.getChannelData(ch)[i]-b.getChannelData(ch)[i]));
                        return max;
                      }
                      // Track local mean cycle periods with interpolated positive crossings.
                      // Skip noise chatter using half-period spacing. Report frequency spread.
                      function wobble(buf){
                        const samples=buf.getChannelData(0), estimates=[];
                        for(let at=4096;at+2048<n;at+=2048){
                          let lo=null,hi=null,count=0;
                          for(let i=at+1;i<at+2048;i++)
                            if(samples[i-1]<=0&&samples[i]>0){
                              const crossing=i-1-samples[i-1]/(samples[i]-samples[i-1]);
                              if(hi!==null&&crossing-hi<24)continue;
                              if(lo===null)lo=crossing;
                              hi=crossing;count++;
                            }
                          if(count>5)estimates.push(rate*(count-1)/(hi-lo));
                        }
                        return Math.max(...estimates)-Math.min(...estimates);
                      }
                      const dry=await render([],1000),light=await render([[0,vinyl(true,1)]],1000),
                        heavy=await render([[0,vinyl(true,2)]],1000);
                      const noiseLight=await render([[0,vinyl(true,1)]]),noiseHeavy=await render([[0,vinyl(true,2)]]),
                        noiseRepeat=await render([[0,vinyl(true,2)]]);
                      const highLight=await render([[0,vinyl(true,1)]],12000),highHeavy=await render([[0,vinyl(true,2)]],12000),
                        lowLight=await render([[0,vinyl(true,1)]],30),lowHeavy=await render([[0,vinyl(true,2)]],30);
                      const gateOn=32768,gateOff=45056;
                      const gate=await render([[0,vinyl(true,2)],[gateOn,{performanceGater:true,gaterDivision:4}],
                                                    [gateOff,{performanceGater:false}]],1000);
                      const repeatOn=24576,vinylOn=32768,vinylOff=65536;
                      const repeat=[[repeatOn,{performanceBeatRepeat:true,repeatDivision:2}]];
                      const beat=await render(repeat,1000);
                      const both=await render([...repeat,[vinylOn,vinyl(true,2)],[vinylOff,vinyl(false)]],1000);
                      // A project reset invalidates the old delay/filter state. With no new signal
                      // the new Vinyl output has exactly the noise of a fresh quiet activation.
                      const reset=65536,again=73728;
                      const oldThenSilence=(ch,i)=>i<reset?.4*Math.sin(2*Math.PI*1000*i/rate+ch*.6):0;
                      const switched=await render([[0,vinyl(true,2)],[reset,{repeatHistoryReset:true}],[again,vinyl(true,2)]],0,oldThenSilence);
                      const clean=await render([[again,vinyl(true,2)]]);
                      URL.revokeObjectURL(url);
                      return {dryWobble:wobble(dry),lightWobble:wobble(light),heavyWobble:wobble(heavy),
                        lightNoise:rms(noiseLight),heavyNoise:rms(noiseHeavy),noisePeak:peak(noiseHeavy),
                        stereoNoise:noiseHeavy.getChannelData(0).some((v,i)=>v!==noiseHeavy.getChannelData(1)[i]),
                        reproducibleNoise:compare(noiseHeavy,noiseRepeat,0,n),
                        highLight:rms(highLight),highHeavy:rms(highHeavy),lowLight:rms(lowLight),lowHeavy:rms(lowHeavy),
                        midLight:rms(light),midHeavy:rms(heavy),
                        gateBefore:compare(heavy,gate,0,gateOn),gateGap:rms(gate,0,gateOn+4000,gateOn+5000),
                        gateAfter:compare(heavy,gate,gateOff,n),
                        repeatChanged:compare(beat,both,vinylOn+4096,vinylOff),
                        repeatSurvived:compare(beat,both,vinylOff,n),
                        resetDry:rms(switched,0,reset,again),freshNoise:compare(clean,switched,again,n)};
                    }""")
                    self.assertGreater(result["lightWobble"], result["dryWobble"]+0.5, result)
                    self.assertGreater(result["heavyWobble"], result["lightWobble"]*1.5, result)
                    self.assertGreater(result["lightNoise"], .0002, result)
                    self.assertGreater(result["heavyNoise"], result["lightNoise"]*2, result)
                    self.assertGreater(result["noisePeak"], result["heavyNoise"]*4, result)
                    self.assertTrue(result["stereoNoise"], result)
                    self.assertLess(result["highLight"], result["midLight"]*.8, result)
                    self.assertLess(result["highHeavy"], result["highLight"]*.8, result)
                    self.assertLess(result["lowHeavy"], result["lowLight"]*.8, result)
                    self.assertGreater(result["midHeavy"], .1, result)
                    self.assertGreater(result["repeatChanged"], .02, result)
                    for key in ("reproducibleNoise", "gateBefore", "gateGap", "gateAfter",
                                "repeatSurvived", "resetDry", "freshNoise"):
                        self.assertLess(result[key], 1e-6, (key, result))
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_grid_reverser_reverses_consecutive_stereo_segments(self):
        from playwright.sync_api import sync_playwright
        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None, args=["--mute-audio"],
                ) as browser:
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/audio.js")
                    results = page.evaluate("""async () => {
                      const source=await (await fetch('/rhythm-fx.js')).text();
                      const registered='registerProcessor("rhythm-grid-fx",RhythmGridFX);';
                      if(!source.includes(registered))throw Error('Grid FX registration moved');
                      const url=URL.createObjectURL(new Blob([source.replace(registered,`
                        registerProcessor("rhythm-grid-fx", class extends RhythmGridFX {
                          constructor({processorOptions}) {
                            super();this.events=processorOptions.events;
                            this.port.onmessage({data:{bpm:processorOptions.bpm}});
                          }
                          process(inputs,outputs) {
                            for(const [at,data] of this.events)
                              if(this.frame===at)this.port.onmessage({data});
                            return super.process(inputs,outputs);
                          }
                        });
                      `)],{type:'application/javascript'}));
                      const rate=48000, onset=32768, release=262144, frames=release+256;
                      const data=Array.from({length:2},(_,ch)=>{
                        let n=75+ch;
                        return Float32Array.from({length:frames},()=>{
                          n=(Math.imul(n,1664525)+1013904223)>>>0;
                          return n/2147483648-1;
                        });
                      });
                      async function run(events,n=frames,bpm=120){
                        const ctx=new OfflineAudioContext(2,n,rate);
                        await ctx.audioWorklet.addModule(url);
                        const fx=new AudioWorkletNode(ctx,'rhythm-grid-fx',{outputChannelCount:[2],processorOptions:{events,bpm}});
                        const pcm=ctx.createBuffer(2,n,rate);
                        data.forEach((samples,ch)=>pcm.copyToChannel(samples.slice(0,n),ch));
                        const input=ctx.createBufferSource();input.buffer=pcm;
                        input.connect(fx).connect(ctx.destination);input.start();return ctx.startRendering();
                      }
                      const reverse=(on,division=1)=>({performanceReverser:on,reverserDivision:division});
                      const check=(out,first,last,expected)=>{
                        let peak=0;
                        for(let ch=0;ch<2;ch++)for(let i=first;i<last;i++)
                          peak=Math.max(peak,Math.abs(out.getChannelData(ch)[i]-expected(ch,i)));
                        return peak;
                      };
                      const index=(i,start,period)=>{
                        const within=(i-start)%period;
                        return i-1-2*within;
                      };
                      const records=[];
                      for(const division of [1,4]){
                        const period=24000/division;
                        const out=await run([[onset,reverse(true,division)],[release,reverse(false)]]);
                        records.push({division,before:check(out,0,onset,(ch,i)=>data[ch][i]),
                          reversed:check(out,onset,release,(ch,i)=>data[ch][index(i,onset,period)]),
                          released:check(out,release,frames,(ch,i)=>data[ch][i])});
                      }
                      // At 40 BPM a quarter spans 72000 frames, beyond half the
                      // old two-second ring. Verify no overlap with incoming writes.
                      const slowOn=98304;
                      const slow=await run([[slowOn,reverse(true,1)],[release,reverse(false)]],frames,40);
                      const slowTempo=check(slow,slowOn,release,(ch,i)=>data[ch][index(i,slowOn,72000)]);
                      const change=98304;
                      const switched=await run([[onset,reverse(true,1)],[change,reverse(true,4)],[release,reverse(false)]]);
                      const originalRate=check(switched,onset,change,(ch,i)=>data[ch][index(i,onset,24000)]);
                      const changedRate=check(switched,change,release,(ch,i)=>data[ch][index(i,change,6000)]);
                      const gateOn=65536,gateOff=77824;
                      const gate=await run([[onset,reverse(true,1)],[gateOn,{performanceGater:true,gaterDivision:4}],
                                            [gateOff,{performanceGater:false}],[release,reverse(false)]]);
                      const gateGap=check(gate,gateOn+4000,gateOn+5000,()=>0);
                      const afterGate=check(gate,gateOff,release,(ch,i)=>data[ch][index(i,onset,24000)]);
                      // Reverser consumes Beat Repeat's stage output, not the legacy dry ring.
                      // Releasing reverse must not restart or lose the originally captured repeat.
                      const repeatOn=24576,reverseOn=49152,reverseOff=98304;
                      const repeats=[[repeatOn,{performanceBeatRepeat:true,repeatDivision:2}]];
                      const beat=await run(repeats);
                      const both=await run([...repeats,[reverseOn,reverse(true,4)],[reverseOff,reverse(false)]]);
                      const stacked=check(both,reverseOn,reverseOff,(ch,i)=>beat.getChannelData(ch)[index(i,reverseOn,6000)]);
                      const repeatSurvives=check(both,reverseOff,frames,(ch,i)=>beat.getChannelData(ch)[i]);
                      const early=await run([[128,reverse(true,1)],[32768,reverse(false)]],33024);
                      const earlyDry=check(early,0,24000,(ch,i)=>data[ch][i]);
                      const earlyReverse=check(early,24000,32768,(ch,i)=>data[ch][index(i,24000,24000)]);
                      const resetAt=65536,nextPress=65664,nextReady=resetAt+24000;
                      const next=await run([[onset,reverse(true,1)],[resetAt,{repeatHistoryReset:true}],
                                           [nextPress,reverse(true,1)],[131072,reverse(false)]],131328);
                      const resetDry=check(next,resetAt,nextReady,(ch,i)=>data[ch][i]);
                      const newReverse=check(next,nextReady,131072,(ch,i)=>data[ch][index(i,nextReady,24000)]);
                      URL.revokeObjectURL(url);
                      return {records,slowTempo,originalRate,changedRate,gateGap,afterGate,stacked,repeatSurvives,
                        earlyDry,earlyReverse,resetDry,newReverse};
                    }""")
                    for row in results["records"]:
                        for key in ("before", "reversed", "released"):
                            self.assertLess(row[key], 1e-6, (key, row))
                    for key in ("slowTempo", "originalRate", "changedRate", "gateGap", "afterGate", "stacked",
                                "repeatSurvives", "earlyDry", "earlyReverse", "resetDry", "newReverse"):
                        self.assertLess(results[key], 1e-6, results)
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_grid_phaser_variants_spectral_motion_and_independent_families(self):
        from playwright.sync_api import sync_playwright
        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None, args=["--mute-audio"],
                ) as browser:
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/audio.js")
                    results = page.evaluate("""async () => {
                      const source=await (await fetch('/rhythm-fx.js')).text();
                      const registered='registerProcessor("rhythm-grid-fx",RhythmGridFX);';
                      if(!source.includes(registered))throw Error('Grid FX registration moved');
                      const url=URL.createObjectURL(new Blob([source.replace(registered,`
                        registerProcessor("rhythm-grid-fx", class extends RhythmGridFX {
                          constructor({processorOptions}) {
                            super();this.events=processorOptions.events;
                            this.port.onmessage({data:{bpm:120}});
                          }
                          process(inputs,outputs) {
                            for(const [at,data] of this.events)
                              if(this.frame===at)this.port.onmessage({data});
                            return super.process(inputs,outputs);
                          }
                        });
                      `)],{type:'application/javascript'}));
                      const rate=48000, length=98304, n=4096, bins=[7,19,37,67,137,289,503,827];
                      const data=Array.from({length:2},(_,ch)=>Float32Array.from({length},(_,i)=>
                        .07*bins.reduce((v,b)=>v+Math.sin(2*Math.PI*b*i/n+ch*.8),0)));
                      async function run(events){
                        const ctx=new OfflineAudioContext(2,length,rate);
                        await ctx.audioWorklet.addModule(url);
                        const fx=new AudioWorkletNode(ctx,'rhythm-grid-fx',{outputChannelCount:[2],processorOptions:{events}});
                        const pcm=ctx.createBuffer(2,length,rate);
                        data.forEach((samples,ch)=>pcm.copyToChannel(samples,ch));
                        const input=ctx.createBufferSource();input.buffer=pcm;
                        input.connect(fx).connect(ctx.destination);input.start();return ctx.startRendering();
                      }
                      const phaser=(on,variant=1)=>({performancePhaser:on,phaserVariant:variant});
                      const repeat=(on,division=4)=>({performanceBeatRepeat:on,repeatDivision:division});
                      const compare=(a,b,first,last)=>{
                        let peak=0;
                        for(let ch=0;ch<2;ch++)for(let i=first;i<last;i++)
                          peak=Math.max(peak,Math.abs(a.getChannelData(ch)[i]-b.getChannelData(ch)[i]));
                        return peak;
                      };
                      const silence=(a,first,last)=>{
                        let peak=0;
                        for(let ch=0;ch<2;ch++)for(let i=first;i<last;i++)
                          peak=Math.max(peak,Math.abs(a.getChannelData(ch)[i]));
                        return peak;
                      };
                      function amplitudes(buf,at){
                        const y=buf.getChannelData(0);
                        return bins.map(b=>{
                          let re=0,im=0;
                          for(let i=0;i<n;i++){const angle=2*Math.PI*b*i/n;re+=y[at+i]*Math.cos(angle);im+=y[at+i]*Math.sin(angle);}
                          return 2*Math.hypot(re,im)/n;
                        });
                      }
                      const dry=await run([]), light=await run([[0,phaser(true,1)]]),
                        heavy=await run([[0,phaser(true,2)]]);
                      const ratios=(out,at)=>amplitudes(out,at).map((a,i)=>a/amplitudes(dry,at)[i]);
                      const early=ratios(light,8192),late=ratios(light,28672);
                      const spectralRange=Math.max(...early)-Math.min(...early);
                      const spectralMotion=Math.max(...early.map((v,i)=>Math.abs(v-late[i])));
                      const gateOn=32768,gateOff=45056;
                      const stacked=await run([[0,phaser(true,1)],[gateOn,{performanceGater:true,gaterDivision:4}],
                                              [gateOff,{performanceGater:false}]]);
                      const beatOn=24576, phaseOn=32768,phaseOff=45056,beatOff=65536;
                      const beat=await run([[beatOn,repeat(true,2)],[beatOff,repeat(false)]]),
                        beatPhase=await run([[beatOn,repeat(true,2)],[phaseOn,phaser(true,2)],
                                              [phaseOff,phaser(false)],[beatOff,repeat(false)]]);
                      URL.revokeObjectURL(url);
                      return {spectralRange,spectralMotion,early,late,heavyDifferent:compare(light,heavy,8192,32768),
                        dryDifference:compare(dry,light,8192,32768),gateBefore:compare(light,stacked,0,gateOn),
                        gateGap:silence(stacked,gateOn+4000,gateOn+5000),gateAfter:compare(light,stacked,gateOff,length),
                        phaseOnBeat:compare(beat,beatPhase,phaseOn+1024,phaseOff),
                        beatAfter:compare(beat,beatPhase,phaseOff,beatOff),dryAfter:compare(dry,beatPhase,beatOff,length)};
                    }""")
                    for key,minimum in (("spectralRange",.15),("spectralMotion",.1),("heavyDifferent",.05),
                                        ("dryDifference",.05),("phaseOnBeat",.05)):
                        self.assertGreater(results[key],minimum,results)
                    for key in ("gateBefore","gateGap","gateAfter","beatAfter","dryAfter"):
                        self.assertLess(results[key],1e-6,results)
            finally:
                server.shutdown()
                thread.join(timeout=5)

    def test_validated_lab_load_excludes_the_previous_projects_wet_audio(self):
        from playwright.sync_api import sync_playwright

        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None, args=["--mute-audio"],
                ) as browser:
                    modes = {}

                    def instrument(route):
                        response = route.fetch()
                        route.fulfill(response=response, body=response.text() + "\nwindow.wetProbe={rig,stop};")

                    for mode in ("dry", "down", "stop", "bad-load", "bad-send", "load", "new-send", "saved-send"):
                        with browser.new_context() as context:
                            page = context.new_page()
                            page.route("**/lab.js", instrument)
                            page.goto(f"http://127.0.0.1:{server.server_port}/")
                            page.wait_for_function("!!window.wetProbe")
                            modes[mode] = page.evaluate("""async mode => {
                              const {rig,stop}=window.wetProbe, rate=48000;
                              const ctx=new OfflineAudioContext(2,Math.ceil(rate*1.35),rate);
                              document.querySelector('#save').click();
                              const project=JSON.parse(localStorage.getItem('circuitbuddy.pattern.v3'));
                              if(!project || project.version!==3) throw Error('failed to prepare project');
                              project.bpm=['load','new-send','saved-send'].includes(mode)?60:120;
                              project.steps.forEach(step=>step.on=false);
                              if(mode==='bad-load') project.version=99;
                              if(mode==='bad-send') project.tracks[0].stockDelaySend=128;
                              if(mode==='saved-send') Object.assign(project.tracks[0],{stockDelaySend:127,stockReverbSend:127});
                              localStorage.setItem('circuitbuddy.pattern.v3',JSON.stringify(project));

                              rig.ctx=ctx;rig.filter=ctx.createBiquadFilter();
                              rig.output=ctx.createGain();rig.input=ctx.createGain();
                              rig.filter.connect(rig.output).connect(ctx.destination);
                              rig.tempo(120);rig.master(project.master,project.filter,false);
                              const sample=ctx.createBuffer(1,576,rate),data=sample.getChannelData(0);
                              for(let i=0;i<data.length;i++)
                                data[i]=.6*Math.sin(i*2*Math.PI*750/rate)*Math.sin(Math.PI*i/data.length)**2;
                              rig.drums=[sample];
                              const vars=[64,0,127,64,0,0,127,0], amount=mode==='dry'?0:127;
                              rig.setRhythmSends(0,{delay:amount,reverb:amount});
                              rig.drum(0,127,.095,vars,0);
                              const paused=ctx.suspend(.12), pcm=ctx.startRendering();
                              await paused;
                              if(mode==='down')rig.setRhythmSends(0,{delay:0,reverb:0});
                              if(mode==='stop')stop();
                              if(['load','bad-load','bad-send','new-send','saved-send'].includes(mode))document.querySelector('#load').click();
                              if(['load','new-send','saved-send'].includes(mode)){
                                if(mode==='new-send')rig.setRhythmSends(0,{delay:127,reverb:127});
                                rig.drum(0,127,.68,vars,0);
                              }
                              await ctx.resume();
                              const out=await pcm;
                              const windows={
                                room:[.128,.195],echo:[.343,.37],feedback:[.593,.62],
                                stale:[.128,.67],dryHit:[.68,.695],newRoom:[.703,.755],
                                fastEcho:[.93,.95],newEcho:[1.18,1.2],
                              };
                              function rms(samples,lo,hi){
                                let energy=0,from=Math.round(lo*rate),to=Math.round(hi*rate);
                                for(let i=from;i<to;i++)energy+=samples[i]**2;
                                return Math.sqrt(energy/(to-from));
                              }
                              return {
                                status:document.querySelector('#status').textContent,
                                ...Object.fromEntries(Object.entries(windows).map(([name,[lo,hi]])=>
                                  [name,[0,1].map(ch=>rms(out.getChannelData(ch),lo,hi))])),
                              };
                            }""", mode)
            finally:
                server.shutdown()
                thread.join()

        for ch in range(2):
            for mode in ("down", "stop", "bad-load", "bad-send"):
                for name, level in (("room", 0.001), ("echo", 0.01), ("feedback", 0.001)):
                    self.assertGreater(modes[mode][name][ch], level, (mode, name, ch, modes[mode]))
            self.assertLess(modes["dry"]["stale"][ch], 1e-6, modes["dry"])
            for mode in ("load", "new-send", "saved-send"):
                self.assertIn("Reloaded from this browser", modes[mode]["status"])
                self.assertLess(modes[mode]["stale"][ch], 1e-6, (mode, ch, modes[mode]))
                self.assertGreater(modes[mode]["dryHit"][ch], 0.02, (mode, ch, modes[mode]))
            # The new dry hit still uses the resonant master filter. Allow its
            # small decay without allowing a wet room return.
            self.assertLess(modes["load"]["newRoom"][ch], 1e-4, modes["load"])
            self.assertLess(modes["load"]["newEcho"][ch], 1e-6, modes["load"])
            for mode in ("new-send", "saved-send"):
                self.assertGreater(modes[mode]["newRoom"][ch], 0.001, modes[mode])
                self.assertLess(modes[mode]["fastEcho"][ch], 0.0005, modes[mode])
                self.assertGreater(modes[mode]["newEcho"][ch], 0.01, modes[mode])
        for mode in ("bad-load", "bad-send"):
            self.assertIn("Could not read saved pattern", modes[mode]["status"])
