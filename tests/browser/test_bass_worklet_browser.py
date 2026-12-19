"""Chromium PCM regression for the production FM-1 Bass worklet."""
import os
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class QuietServer(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


@unittest.skipUnless(os.getenv("CB_BROWSER_BASS_WORKLET_TEST") == "1", "opt-in Chromium PCM")
class TestBassWorklet(unittest.TestCase):
    def test_production_worklet_pitch_cutoff_and_gate_isolation(self):
        from playwright.sync_api import sync_playwright

        web = Path(__file__).resolve().parents[2] / "web"
        with ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietServer, directory=str(web))) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                    args=["--mute-audio", "--autoplay-policy=no-user-gesture-required"],
                ) as browser:
                    page = browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/audio.js")
                    result = page.evaluate("""async () => {
                      const {createBassAudio} = await import('/bass-audio.js');
                      function tone(x, rate, hz) {
                        let a=0,b=0;
                        for(let i=0;i<x.length;i++){
                          const w=x[i]*(0.5-0.5*Math.cos(2*Math.PI*i/x.length));
                          a+=w*Math.cos(2*Math.PI*i*hz/rate);
                          b+=w*Math.sin(2*Math.PI*i*hz/rate);
                        }
                        return Math.hypot(a,b)/x.length;
                      }
                      function rms(x) { return Math.sqrt(x.reduce((s,v)=>s+v*v,0)/x.length); }
                      // Capture on the audio render thread, not via main-thread
                      // ScriptProcessor callbacks whose timestamps may jump/repeat.
                      const recorderSource = `
                        class BassPcmRecorder extends AudioWorkletProcessor {
                          constructor({processorOptions: {first, count}}) {
                            super();
                            this.first=first;
                            this.end=first+count;
                            this.next=first;
                            this.pcm=[new Float32Array(count),new Float32Array(count)];
                          }
                          process([input], [output]) {
                            const first=Math.max(this.first,currentFrame);
                            const end=Math.min(this.end,currentFrame+output[0].length);
                            if(end<=first)return true;
                            if(first!==this.next || input.length!==2 ||
                               input[0].length<end-currentFrame || input[1].length<end-currentFrame) {
                              this.port.postMessage({error:'Non-contiguous stereo Bass PCM at frame '+first});
                              return false;
                            }
                            for(let c=0;c<2;c++)
                              this.pcm[c].set(input[c].subarray(first-currentFrame,end-currentFrame),first-this.first);
                            this.next=end;
                            if(end<this.end)return true;
                            this.port.postMessage({pcm:this.pcm},this.pcm.map(x=>x.buffer));
                            return false;
                          }
                        }
                        registerProcessor('test-bass-pcm',BassPcmRecorder);
                      `;
                      const recorderURL=URL.createObjectURL(new Blob([recorderSource],{type:'text/javascript'}));
                      async function run(rate) {
                        const ctx=new AudioContext({sampleRate:rate});
                        const active=ctx.createGain(), peer=ctx.createGain();
                        const merger=ctx.createChannelMerger(2);
                        active.connect(merger,0,0);peer.connect(merger,0,1);
                        let tap;
                        try {
                          await ctx.resume();
                          await ctx.audioWorklet.addModule(recorderURL);
                          const [voice, separate]=await Promise.all([
                            createBassAudio(ctx,active),createBassAudio(ctx,peer),
                          ]);
                          const first=Math.round((ctx.currentTime+.25)*rate), base=first/rate;
                          tap=new AudioWorkletNode(ctx,'test-bass-pcm',{
                            numberOfInputs:1, numberOfOutputs:1, outputChannelCount:[1],
                            channelCount:2, channelCountMode:'explicit',
                            processorOptions:{first,count:Math.round(2.44*rate)},
                          });
                          const recorded=new Promise((resolve,reject)=>{
                            const timeout=setTimeout(()=>reject(Error('Bass PCM capture timed out')),8000);
                            tap.onprocessorerror=()=>{
                              clearTimeout(timeout);
                              reject(Error('Bass PCM recorder failed'));
                            };
                            tap.port.onmessage=({data})=>{
                              clearTimeout(timeout);
                              if(data.error)reject(Error(data.error));
                              else resolve(data.pcm);
                            };
                          });
                          merger.connect(tap).connect(ctx.destination);
                          const time = n => base+n;
                          voice.setCutoff(32,time(0));
                          const keyA=voice.noteOn(45,110,'keys',time(.08));
                          const keyB=voice.noteOn(45,110,'keys',time(.30));
                          const step=voice.noteOn(45,110,'sequencer',time(.43));
                          if(separate.noteOff(keyA,time(.54))) throw Error('Bass ref crossed instances');
                          if(!voice.noteOff(keyA,time(.54)) || voice.noteOff(keyA,time(.55)))
                            throw Error('Bass ref released twice');
                          voice.noteOff(step,time(.70));
                          voice.setCutoff(104,time(.92));
                          voice.noteOff(keyB,time(1.35));
                          const fresh=voice.noteOn(45,110,'keys',time(1.90));
                          const secondStep=voice.noteOn(45,110,'sequencer',time(1.99));
                          voice.noteOff(fresh,time(2.03));
                          voice.noteOff(secondStep,time(2.14));
                          separate.setCutoff(104,time(0));
                          const own=separate.noteOn(57,110,'keys',time(1.5));
                          separate.noteOff(own,time(1.85));
                          const capture=await recorded;
                          const get=(c,a,b)=>capture[c].subarray(Math.round(a*rate),Math.round(b*rate));
                          const x=get(0,.94,1.32), low=get(0,.49,.90);
                          const pitch=(x,from,to)=>{
                            let best=[0,0];
                            for(let f=from;f<=to;f+=.1){
                              const v=tone(x,rate,f); if(v>best[1]) best=[f,v];
                            }
                            return best[0];
                          };
                          const h=x=>tone(x,rate,550)/tone(x,rate,110);
                          const result={
                            rate:ctx.sampleRate,pitch:pitch(x,103,124),
                            clear:rms(get(0,0,.06)), audible:rms(x),
                            afterFirstRef:rms(get(0,.58,.68)),
                            afterSequencer:rms(get(0,.75,.88)),
                            lowH:h(low),highH:h(x),
                            beforeRelease:rms(get(0,1.19,1.33)),
                            tail:rms(get(0,1.37,1.43)),
                            settled:rms(get(0,1.73,1.87)),
                            retrigger:rms(get(0,1.97,2.02)),
                            sequencerSurvived:rms(get(0,2.06,2.12)),
                            peerQuiet:rms(get(1,.1,1.4)),
                            peerPitch:pitch(get(1,1.53,1.81),208,238),
                            peerOwn:rms(get(1,1.55,1.80)),
                          };
                          voice.dispose();separate.dispose();
                          return result;
                        } finally {tap?.disconnect();tap?.port.close();await ctx.close();}
                      }
                      let outputs;
                      try { outputs=await Promise.all([run(44100),run(48000)]); }
                      finally {URL.revokeObjectURL(recorderURL);}
                      let failure='';
                      const ctx=new AudioContext();
                      try {
                        await createBassAudio(ctx,ctx.destination,{wasmURL:'/missing-bass.wasm'});
                      } catch(error) {failure=error.message;}
                      finally {await ctx.close();}
                      return {outputs,failure};
                    }""")
            finally:
                server.shutdown()
                thread.join()
        self.assertIn("Bass", result["failure"])
        for r in result["outputs"]:
            with self.subTest(rate=r["rate"], pcm=r):
                self.assertAlmostEqual(r["pitch"], 110, delta=1.5)
                self.assertLess(r["clear"], 1e-7)
                self.assertGreater(r["audible"], .002)
                self.assertGreater(r["afterFirstRef"], .0002)
                self.assertGreater(r["afterSequencer"], .0002)
                self.assertGreater(r["highH"], r["lowH"]*2)
                self.assertGreater(r["beforeRelease"], .002)
                self.assertGreater(r["tail"], .0001)
                self.assertLess(r["settled"], r["tail"]*.03)
                self.assertGreater(r["retrigger"], .002)
                self.assertGreater(r["sequencerSurvived"], .002)
                self.assertLess(r["peerQuiet"], 1e-7)
                self.assertAlmostEqual(r["peerPitch"], 220, delta=1.5)
                self.assertGreater(r["peerOwn"], .002)
        if os.getenv("CB_BASS_PCM_REPORT") == "1":
            print(result)
