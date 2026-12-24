"""External Sample Rec captures a synthetic microphone, never the user's input."""
import itertools
import math
import os
import statistics
import struct
import tempfile
import threading
import unittest
import wave
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from test_rhythm_mixer_mute_audio import QuietServer


@unittest.skipUnless(os.getenv("CB_BROWSER_RHYTHM_MIXER_TEST") == "1", "opt-in Chromium Rhythm test")
class RhythmExternalSampleRec(unittest.TestCase):
    def test_permission_cancel_audition_and_download(self):
        self._permission_cancel_audition_and_download()

    def test_source_gap_preserved_without_misreporting_pitch(self):
        self._permission_cancel_audition_and_download(inject_gap=True)

    def _permission_cancel_audition_and_download(self, inject_gap=False):
        from playwright.sync_api import expect, sync_playwright

        web = Path(__file__).resolve().parents[2] / "web"
        with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(
            ("127.0.0.1", 0), partial(QuietServer, directory=str(web))
        ) as server:
            tone = Path(tmp) / "synthetic-input.wav"
            rate = 48000
            with wave.open(str(tone), "wb") as out:
                out.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                out.writeframes(b"".join(struct.pack("<h", round(6700 * math.sin(2 * math.pi * 750 * i / rate)))
                                         for i in range(rate)))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with sync_playwright() as pw, pw.chromium.launch(
                    executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                    args=["--mute-audio", "--autoplay-policy=no-user-gesture-required",
                          "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream",
                          f"--use-file-for-fake-audio-capture={tone}"],
                ) as browser:
                    page = browser.new_page()
                    page.add_init_script("""
                        const media=navigator.mediaDevices, real=media.getUserMedia.bind(media);
                        const start=AudioBufferSourceNode.prototype.start;
                        AudioBufferSourceNode.prototype.start=function(...args){
                          if(this.buffer?.numberOfChannels===2)probe.preview=this.buffer;
                          return start.apply(this,args);
                        };
                        // Independently tap the real fake microphone *before*
                        // CircuitBuddy's capture processor. A heavily scheduled
                        // browser may deliver silent 10/20 ms input blocks.
                        const add=AudioWorklet.prototype.addModule;
                        AudioWorklet.prototype.addModule=async function(url,...args){
                          const result=await add.call(this,url,...args);
                          if(String(url).includes("rhythm-resample-worklet.js")){
                            const code=`class SourceProbe extends AudioWorkletProcessor {
                              constructor(){
                                super();this.samples=new Float32Array(sampleRate*8);this.frames=0;
                                this.port.onmessage=()=>{
                                  const snapshot=this.samples.slice(0,this.frames);
                                  this.port.postMessage(snapshot,[snapshot.buffer]);
                                  this.samples=null;
                                };
                              }
                              process([input],[output]){
                                if(!this.samples)return false;
                                const n=Math.min(output[0].length,this.samples.length-this.frames);
                                for(let i=0;i<n;i++)this.samples[this.frames++]=input?.[0]?.[i]??0;
                                return true;
                              }
                            };registerProcessor("cb-test-source-probe", SourceProbe);`;
                            const path=URL.createObjectURL(new Blob([code],{type:"text/javascript"}));
                            try{await add.call(this,path);}finally{URL.revokeObjectURL(path);}
                          }
                          return result;
                        };
                        const input=AudioContext.prototype.createMediaStreamSource;
                        AudioContext.prototype.createMediaStreamSource=function(stream){
                          const source=input.call(this,stream);
                          if(!probe.boost){
                            let actual=source;
                            if(probe.injectGap){
                              // A deliberate input-side interruption provides
                              // a deterministic regression for the flaky count.
                              actual=this.createGain();source.connect(actual);probe.gapGain=actual;
                            }
                            const tap=new AudioWorkletNode(this,"cb-test-source-probe",{
                              channelCount:1,channelCountMode:"explicit",outputChannelCount:[1]});
                            actual.connect(tap);tap.connect(this.destination);probe.sourceTap=tap;
                            return actual;
                          }
                          const gain=this.createGain();
                          gain.gain.value=8;
                          source.connect(gain);
                          probe.boostGain=gain;
                          return gain;
                        };
                        window.probe={calls:[], streams:[], mode:"real", preview:null, boost:false};
                        media.getUserMedia=async constraints=>{
                          probe.calls.push(constraints);
                          if(probe.mode==="deny")throw new DOMException("Test denial","NotAllowedError");
                          if(probe.mode==="pause")await new Promise(resolve=>{probe.resume=resolve;});
                          const stream=await real(constraints);
                          probe.streams.push(stream);
                          return stream;
                        };
                    """)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    sample = page.locator("#sampleRecKey")
                    record = page.locator("#recordOrgan")
                    slots = page.get_by_role("group", name="Sample Rec slots")
                    source = page.get_by_role("combobox", name="Recording source")
                    status = page.locator("#status")
                    meter = page.get_by_role("meter", name="Input level")
                    sample.click()
                    expect(source).to_have_value("resample", timeout=2300)
                    expect(meter).to_be_hidden()
                    source.select_option("external")
                    self.assertEqual(page.evaluate("probe.calls.length"), 0)
                    slots.get_by_role("button", name="Slot 1: Kick").click()
                    expect(record).to_be_disabled()
                    slots.get_by_role("button", name="Slot 9: Empty").click()
                    expect(record).to_have_accessible_name("Record external input")

                    page.evaluate('probe.mode="deny"')
                    record.click()
                    expect(status).to_contain_text("permission")
                    expect(slots.get_by_role("button", name="Slot 9: Empty")).to_be_visible()
                    expect(record).to_be_enabled()

                    page.evaluate('probe.mode="pause"')
                    record.click()
                    page.wait_for_function("Boolean(probe.resume)")
                    expect(meter).to_be_hidden()
                    sample.click(modifiers=["Shift"])
                    expect(page.get_by_role("group", name="Live Drum Pads")).to_be_visible()
                    page.evaluate("probe.resume()")
                    page.wait_for_function('probe.streams[0]?.getAudioTracks()[0].readyState==="ended"')
                    sample.click()
                    expect(slots.get_by_role("button", name="Slot 9: Empty")).to_be_visible()

                    page.evaluate('probe.mode="real"')
                    page.evaluate("value=>{probe.injectGap=value;}", inject_gap)
                    record.click()
                    expect(record).to_have_accessible_name("Stop external recording")
                    expect(meter).to_be_visible(timeout=1800)
                    page.wait_for_function('document.querySelector("#sampleRecInputLevel")?.value > -25')
                    self.assertLess(float(meter.get_attribute("value")), -3)
                    expect(page.locator("#sampleRecInputClip")).to_be_empty()
                    self.assertEqual(page.evaluate("probe.calls.length"), 3)
                    page.wait_for_timeout(620)
                    if inject_gap:
                        page.evaluate("""()=>{
                          const node=probe.gapGain,start=node.context.currentTime+.015;
                          node.gain.setValueAtTime(0,start);node.gain.setValueAtTime(1,start+.020);
                          probe.gapDone=start+.050;
                        }""")
                        page.wait_for_function("probe.gapGain.context.currentTime>=probe.gapDone")
                    record.click()
                    clip = slots.get_by_role("button", name="Slot 9: External take 9")
                    expect(clip).to_be_visible()
                    expect(meter).to_be_hidden()
                    page.wait_for_function('probe.streams[1]?.getAudioTracks()[0].readyState==="ended"')
                    constraints = page.evaluate("probe.calls.at(-1)")
                    self.assertFalse(constraints["video"])
                    for key in ("echoCancellation", "noiseSuppression", "autoGainControl"):
                        self.assertFalse(constraints["audio"][key])
                    clip.click()
                    page.wait_for_function("probe.preview?.length>0")
                    peak = page.evaluate("Math.max(...probe.preview.getChannelData(0).slice(-12000).map(Math.abs))")
                    self.assertGreater(peak, .05)

                    # Require the entire actual captured buffer to be a
                    # contiguous, exact slice of the independently tapped
                    # microphone input. This proves that real gap samples are
                    # preserved, not inserted/deleted by our capture path.
                    observed = page.evaluate("""async ()=>{
                      const tap=probe.sourceTap;
                      const source=await new Promise(resolve=>{
                        tap.port.onmessage=e=>resolve(e.data);
                        tap.port.postMessage("snapshot");
                      });
                      tap.disconnect();tap.port.close();
                      const clip=probe.preview,left=clip.getChannelData(0),right=clip.getChannelData(1);
                      let offset=-1;
                      // The diagnostic tap connects first, at most a few
                      // render quanta before the production recorder.
                      for(let j=0;j<=Math.min(4096,source.length-left.length);j++){
                        if(source[j]!==left[0])continue;
                        let i=0;for(;i<left.length;i++)if(source[j+i]!==left[i]||left[i]!==right[i])break;
                        if(i===left.length){offset=j;break;}
                      }
                      // Independent rendering of the exact audition buffer
                      // gives the expected 48 kHz mono export, including gaps.
                      const frames=Math.round(clip.length*48000/clip.sampleRate);
                      const offline=new OfflineAudioContext(1,frames,48000);
                      const node=offline.createBufferSource();node.buffer=clip;
                      node.connect(offline.destination);node.start();
                      const expected=(await offline.startRendering()).getChannelData(0);
                      return {offset,sourceFrames:source.length,captureFrames:clip.length,
                        expected:Array.from(expected,x=>Math.max(-32768,Math.min(32767,Math.round(x*32768))))};
                    }""")
                    self.assertGreaterEqual(observed["offset"], 0,
                                            f"capture differed from input: source={observed['sourceFrames']}, "
                                            f"capture={observed['captureFrames']}")

                    with page.expect_download() as transfer:
                        page.get_by_role("button", name="Download WAV").click()
                    download = transfer.value
                    self.assertEqual(download.suggested_filename, "CircuitBuddy-External-09.wav")
                    with wave.open(str(download.path()), "rb") as wav:
                        self.assertEqual((wav.getframerate(), wav.getnchannels(), wav.getsampwidth()), (48000, 1, 2))
                        frames = wav.getnframes()
                        pcm = [row[0] for row in struct.iter_unpack("<h", wav.readframes(frames))]
                    self.assertGreater(frames, 20000)
                    self.assertEqual(frames, len(observed["expected"]))
                    self.assertLessEqual(max(abs(a-b) for a, b in zip(pcm, observed["expected"])), 1,
                                         "WAV export must preserve every measured source frame after rate conversion")
                    # Pitch is the typical local cycle length across the
                    # entire actual take, not crossings per wall time (which
                    # mislabels microphone silence as a pitch change).
                    crossings = [i - a/(b-a) for i, (a, b) in enumerate(itertools.pairwise(pcm)) if a < 0 <= b]
                    self.assertGreater(len(crossings), 150, "the fake microphone needs a substantial audible tone")
                    periods = [b-a for a, b in itertools.pairwise(crossings)]
                    freq = rate/statistics.median(periods)
                    self.assertAlmostEqual(freq, 750, delta=10)
                    tail_crossings = [c for c in crossings if c >= frames-12000]
                    crossing_rate = len(tail_crossings)*4
                    if inject_gap:
                        # Choose the 250 ms window around the measured gap;
                        # a delayed Playwright click need not leave it in the
                        # final window. The source match already proves it is
                        # present in the actual input, not a capture artifact.
                        gap = max(range(len(periods)), key=periods.__getitem__)
                        start = max(0, min(frames-12000, int(crossings[gap]-6000)))
                        gap_crossing_rate = 4*sum(start <= c < start+12000 for c in crossings)
                        self.assertLess(gap_crossing_rate, 740,
                                        "old wall-window pitch check must fail on the intentional gap")
                        self.assertGreater(periods[gap]/rate, .018,
                                           "the input gap must survive the real capture and export")
                    if abs(crossing_rate-750)>10:
                        print(f"Fake microphone gap: wall-window crossings {crossing_rate} Hz, "
                              f"local pitch {freq:.1f} Hz, longest cycle {max(periods)/rate*1000:.1f} ms; "
                              "captured and exported samples verified against source.", flush=True)
                    self.assertFalse(page.evaluate("Boolean(localStorage.getItem('circuitbuddy.pattern.v3'))"))

                    slot10 = slots.get_by_role("button", name="Slot 10: Empty")
                    slot10.click()
                    page.evaluate("probe.boost=true")
                    record.click()
                    expect(record).to_have_accessible_name("Stop external recording")
                    expect(meter).to_be_visible()
                    clip_warning = page.locator("#sampleRecInputClip")
                    expect(clip_warning).to_have_text("Clipping · lower input gain")
                    page.evaluate("probe.boostGain.gain.value=1")
                    page.wait_for_function('document.querySelector("#sampleRecInputLevel").value < -3')
                    expect(clip_warning).to_have_text("Clipping · lower input gain")
                    page.keyboard.press("Escape")
                    expect(clip_warning).to_be_empty()
                    expect(meter).to_be_hidden()
                    page.wait_for_function('probe.streams[2]?.getAudioTracks()[0].readyState==="ended"')
                    expect(slot10).to_be_visible()
                    expect(clip).to_be_visible()
                    expect(meter).to_be_hidden()
                    source.select_option("resample")
                    expect(record).to_have_accessible_name("Start resampling")
                    record.click()
                    expect(record).to_have_accessible_name("Stop resampling")
                    expect(meter).to_be_hidden()
                    page.keyboard.press("Escape")
                    self.assertEqual(page.evaluate("probe.calls.length"), 4)
            finally:
                server.shutdown()
                thread.join(timeout=2)

    def test_progress_waits_for_permission_advances_and_resets(self):
        from playwright.sync_api import expect, sync_playwright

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
                    page.add_init_script("""
                        navigator.mediaDevices.getUserMedia=()=>new Promise(resolve=>{
                          window.startSilentInput=()=>{
                            const ctx=new AudioContext(), dest=ctx.createMediaStreamDestination();
                            window.inputFixture={ctx,dest};
                            resolve(dest.stream);
                          };
                        });
                    """)
                    page.goto(f"http://127.0.0.1:{server.server_port}/")
                    page.locator("#sampleRecKey").click()
                    page.get_by_role("combobox", name="Recording source").select_option("external")
                    record = page.locator("#recordOrgan")
                    progress = page.get_by_role("progressbar", name="Sample recording progress", include_hidden=True)
                    record.click()
                    page.wait_for_function("Boolean(window.startSilentInput)")
                    expect(record).to_have_accessible_name("Cancel external recording")
                    expect(progress).to_be_hidden()
                    page.evaluate("startSilentInput()")
                    expect(progress).to_be_visible()
                    page.wait_for_function('Number(document.querySelector(".sample-rec-progress")'
                                           '.getAttribute("aria-valuenow")) > 0')
                    record.click()
                    expect(progress).to_be_hidden()
                    expect(progress).to_have_attribute("aria-valuenow", "0")
                    expect(page.locator("#status")).to_contain_text("No audio captured")
                    page.wait_for_function('inputFixture.dest.stream.getAudioTracks()[0].readyState==="ended"')
                    page.evaluate("inputFixture.ctx.close()")
            finally:
                server.shutdown()
                thread.join(timeout=2)
