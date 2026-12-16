"""Exercise factory sample selection with tiny source WAVs and a real Web Audio renderer."""
import io
import math
import os
import struct
import tempfile
import unittest
import wave
from collections import Counter

from test_song_simulator import running


def stereo_take(index):
    rate = 32000
    frames = bytearray()
    for n in range(rate // 4):
        # The note lives entirely on the right. Edit must show the same transient we hear.
        sample = round(12000 * math.sin(2 * math.pi * (180 + 40 * index) * n / rate))
        frames.extend(struct.pack("<hh", 0, sample))
    data = io.BytesIO()
    with wave.open(data, "wb") as wav:
        wav.setparams((2, 2, rate, len(frames) // 4, "NONE", "not compressed"))
        wav.writeframes(frames)
    return data.getvalue()


@unittest.skipUnless(os.getenv("CB_BROWSER_AFTERGLOW_TEST"), "Set CB_BROWSER_AFTERGLOW_TEST for Playwright")
class FactoryVoiceTest(unittest.TestCase):
    def test_cold_warm_routing_loop_frames_and_retry(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()
                requests = Counter()

                def send_take(route):
                    index = int(route.request.url.rsplit("/", 1)[1].split(".")[0])
                    requests[index] += 1
                    if index == 3 and requests[index] == 1:
                        route.fulfill(status=503, body="temporarily unavailable")
                    else:
                        route.fulfill(content_type="audio/wav", body=stereo_take(index))

                page.route("**/voice-fixture/*.wav", send_take)
                page.goto(url + "/fm1.html")
                observed = page.evaluate("""async()=>{
                  const {bloomPlayer,validBloomRegions}=await import('/pressure-bloom.js');
                  const ctx=new OfflineAudioContext(2,44100,44100);
                  const takes=[[127,1],[63,0],[127,0],[63,1]].map(([velocity,rr],i)=>({
                    zone:0,root:44,noteStart:41,noteEnd:44,velocity,rr,name:'Fixture '+i,
                    frames:8000,samplerate:32000,loop:1,loopStart:2400,loopEnd:6400,
                    file:'/voice-fixture/'+i+'.wav'
                  }));
                  const p=bloomPlayer(takes),cold=p.readyNote(41,105);
                  const [buffer]=await Promise.all([p.load(ctx,[{pitch:41,velocity:105}]),p.load(ctx,[41])]);
                  const readiness=[cold,p.readyNote(41,105),p.readyNote(41,63),p.readyNote(45)];
                  const missed=p.attack(ctx,ctx.destination,buffer,'soft',41,63,0);
                  // Sampled round robin order must come from RR metadata, not array order.
                  const sources=[],makeSource=ctx.createBufferSource.bind(ctx);
                  ctx.createBufferSource=()=>{const s=makeSource();sources.push(s);return s;};
                  const heard=[];
                  for(const [event,at] of [['a',0],['b',.08],['c',.16]]){
                    p.attack(ctx,ctx.destination,buffer,event,41,105,at);
                    heard.push(p.editor.index);
                    p.release(event,at+.07);
                  }
                  p.select(3);p.setLocked(true);
                  let failed=false;
                  try{await p.load(ctx,[],3);}catch(e){failed=e.message.includes('503');}
                  await p.load(ctx,[],3);
                  const rightPeak=Math.max(...p.editor.peaks.map(([,hi])=>hi));
                  p.attack(ctx,ctx.destination,buffer,'live',42,105,.24);
                  const locked=p.editor.index;
                  p.setLocked(false);
                  const follow=[p.editor.index,p.editor.midi,p.lastMidi];
                  p.setMarker('loopEnd',4800);
                  const edited=p.regions[p.editor.index],last=sources.at(-1);
                  p.release('live',.4);
                  const output=await ctx.startRendering();
                  return {readiness,missed,heard,failed,rightPeak,locked,follow,edited,
                    rate:sources[0].playbackRate.value,original:[sources[0].loopStart,sources[0].loopEnd],
                    adjusted:last.loopEnd,valid:validBloomRegions(p.regions,takes),
                    audible:output.getChannelData(1).some(v=>Math.abs(v)>.01)};
                }""")
                self.assertEqual(requests, {0: 1, 2: 1, 3: 2})
                self.assertEqual(observed["readiness"], [False, True, False, False])
                self.assertFalse(observed["missed"])
                self.assertEqual(observed["heard"], [2, 0, 2])
                self.assertTrue(observed["failed"])
                self.assertGreater(observed["rightPeak"], .30)
                self.assertEqual(observed["locked"], 3)
                self.assertEqual(observed["follow"], [2, 42, 42])
                self.assertAlmostEqual(observed["rate"], 2 ** (-3/12), places=6)
                self.assertEqual(observed["original"], [2400/32000, 6400/32000])
                self.assertEqual(observed["edited"]["loopEnd"], 4800)
                self.assertEqual(observed["adjusted"], 4800/32000)
                self.assertTrue(observed["valid"])
                self.assertTrue(observed["audible"])
