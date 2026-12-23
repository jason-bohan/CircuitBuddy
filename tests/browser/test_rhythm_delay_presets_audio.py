"""Real PCM of the shared stock delay listening models."""
import os
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_SENDS_TEST") == "1", "opt-in Chromium Rhythm")
class DelayPresets(unittest.TestCase):
    def test_fixed_synced_and_alternating_returns(self):
        from playwright.sync_api import sync_playwright

        web=Path(__file__).resolve().parents[2]/"web"
        with ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory=str(web))) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw,pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,args=["--mute-audio"]) as browser:
                    page=browser.new_page()
                    page.goto(f"http://127.0.0.1:{server.server_port}/audio.js")
                    data=page.evaluate("""async ()=>{
                      const {AudioRig}=await import('/audio.js'),rate=48000;
                      async function take(preset,bpm,send=127){
                        const ctx=new OfflineAudioContext(2,rate*4,rate),rig=new AudioRig();
                        rig.ctx=ctx;rig.filter=ctx.createGain();rig.filter.connect(ctx.destination);
                        rig.tempo(bpm);rig.setRhythmDelayPreset(preset);rig.setRhythmSends(0,{delay:send});
                        const src=ctx.createBufferSource(),buf=ctx.createBuffer(1,120,rate);
                        for(let i=0;i<120;i++)buf.getChannelData(0)[i]=.6*Math.sin(i*Math.PI/120);
                        src.buffer=buf;src.connect(rig.rhythmMixer.input(ctx,rig.filter,0));src.start(.025);
                        const out=await ctx.startRendering(),a=out.getChannelData(0),b=out.getChannelData(1);
                        const peaks=[[],[]];for(const [c,x] of [a,b].entries()){
                          let prev=-1000;for(let i=Math.round(.035*rate);i<x.length;i++)if(Math.abs(x[i])>.007&&i-prev>rate*.012){peaks[c].push(i/rate-.025);prev=i;}
                        }
                        return {peaks,dry:a.slice(1200,1320).reduce((s,v)=>s+v*v,0)};
                      }
                      return {all:await Promise.all(Array.from({length:16},(_,i)=>take(i+1,120))),
                        fixed:await take(1,60),slow:await take(11,60),dry:await take(11,120,0)};
                    }""")
                    all_presets=data["all"]
                    expected=[.068,.135,1/24,.0625,1/12,.125,.125,.15,1/6,.375,.25,.25,.3,1/3,.9,.5]
                    for idx,(result,seconds) in enumerate(zip(all_presets,expected),1):
                        self.assertAlmostEqual(result["peaks"][0][0],seconds,delta=.004,msg=f"preset {idx}")
                        self.assertAlmostEqual(result["dry"],data["dry"]["dry"],delta=1e-5)
                    self.assertAlmostEqual(data["fixed"]["peaks"][0][0],.068,delta=.004)
                    self.assertAlmostEqual(data["slow"]["peaks"][0][0],.5,delta=.004)
                    self.assertEqual(data["dry"]["peaks"],[[],[]])
                    for idx in (7,8,10,12,13,15,16):
                        left,right=all_presets[idx-1]["peaks"]
                        self.assertGreater(right[0],left[0]+.025)
                        self.assertGreater(left[1],right[0]+.025)
            finally:
                server.shutdown()
                thread.join(timeout=2)
