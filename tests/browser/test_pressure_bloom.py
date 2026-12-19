"""Exercise the sustained Buddy Play voice through the actual embedded FM-1 keys."""
import copy
import os
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from test_lab_fill_cue import observe_drums
from test_song_simulator import backbeat, call, running

OBSERVE_PAD = """
window.padVoices=[];
const startPad=AudioBufferSourceNode.prototype.start;
AudioBufferSourceNode.prototype.start=function(...args){
  if(this.loop && this.loopStart===2 && this.loopEnd===5){
    const meter=this.context.createAnalyser();
    this.connect(meter);
    const voice={source:this,meter,rate:this.playbackRate.value,at:args[0],ended:false,
      peak(){const a=new Float32Array(meter.fftSize);meter.getFloatTimeDomainData(a);return Math.max(...a);}};
    padVoices.push(voice);
    this.addEventListener('ended',()=>{voice.ended=true;meter.disconnect();});
  }
  return startPad.apply(this,args);
};
"""


def record_two_chords(page, url):
    from playwright.sync_api import expect

    page.route("**/audio.js", observe_drums)
    page.add_init_script(OBSERVE_PAD)
    page.goto(url + "/?pattern=buddy-backbeat&card=sim&keys=pressure-bloom")
    expect(page.locator("#status")).to_contain_text("revision")
    page.locator("#recordOrgan").click()  # Rhythm Record
    expect(page.locator("#padRecState")).to_contain_text("Armed")
    page.locator("#backbeatKeysPlay").click()
    page.wait_for_function("window.hits?.length")
    # Perform two chords on the actual FM-1 controls, timing the test player's
    # gestures from the audible drum clock. Release their middle notes early.
    page.evaluate("""async () => {
      const fm=document.querySelector('#fm').contentDocument;
      const beat=15/Number(document.querySelector('#tempo').value),bar=16*beat;
      const start=hits[0].at+bar*Math.ceil((audioTime()+.12-hits[0].at)/bar);
      for(const [step,type,keys] of [[0,'keydown',[5,7,9]],[3,'keyup',[7]],[6,'keyup',[5,9]],
                                     [8,'keydown',[1,6,8]],[11,'keyup',[6]],[14,'keyup',[1,8]]]){
        const at=start+step*beat;
        while(audioTime()<at)await new Promise(r=>setTimeout(r,4));
        for(const n of keys)fm.querySelector('[aria-label="White key '+n+'"]')
          .dispatchEvent(new KeyboardEvent(type,{key:'Enter',bubbles:true}));
      }
    }""")
    page.frame_locator("#fm").get_by_role("button", name="REC", exact=True).press("Enter")
    expect(page.locator("#padRecState")).to_have_text("6 pad notes")
    page.locator("#backbeatKeysPlay").click()
    page.locator("#panelSave").click()
    expect(page.locator("#status")).to_contain_text("Saved Buddy Backbeat")


def perform_motion_pass(page, url, resonance=False):
    """Overdub using only the named controls, without touching the saved chords."""
    from playwright.sync_api import expect
    if resonance:
        names=["Rhythm Resonance"]
        turns=[[0,12],[2,32],[3,48],[4,67],[5,75],[8,44],[10,26],[12,18],[14,10]]
    else:
        names=["Rhythm Cutoff","Buddy Play Bloom"]
        turns=[[0,21,8],[1,33,8],[2,47,8],[3,62,8],[4,78,8],[5,88,8],
               [8,86,14],[9,72,32],[10,56,52],[11,40,74],[12,26,92],[13,21,76],[14,21,48],[15,21,24]]
    page.route("**/audio.js", observe_drums)
    page.goto(url+"/?pattern=buddy-backbeat&card=sim&keys=pressure-bloom&panel=buddy-play")
    expect(page.locator("#status")).to_contain_text("revision", timeout=15000)
    page.locator("#backbeatKeysPlay").click()
    page.wait_for_function("window.hits?.length")
    page.locator("#recordOrgan").click()  # Record on the emulated Rhythm
    expect(page.locator("#padRecState")).to_contain_text("Recording")
    page.evaluate("""async({names,turns})=>{
      const beat=15/Number(document.querySelector('#tempo').value),bar=beat*16;
      const start=hits[0].at+bar*Math.ceil((audioTime()+.15-hits[0].at)/bar);
      const controls=names.map(name=>document.querySelector('input[aria-label="'+name+'"]'));
      for(const [step,...values] of turns){
        const at=start+(step+.14)*beat;
        while(audioTime()<at)await new Promise(r=>setTimeout(r,3));
        controls.forEach((knob,i)=>{
          if(+knob.value===values[i])return;
          knob.value=values[i];knob.dispatchEvent(new Event('input',{bubbles:true}));
        });
      }
      document.querySelector('#recordOrgan').click();
      document.querySelector('#backbeatKeysPlay').click();
    }""",dict(names=names,turns=turns))
    page.locator("#panelSave").click()
    expect(page.locator("#status")).to_contain_text("Saved Buddy Backbeat")


def perform_peak_move(page, url):
    """Move the existing first-chord Resonance peak while the Rhythm keeps playing."""
    from playwright.sync_api import expect
    page.route("**/audio.js", observe_drums)
    page.goto(url+"/?pattern=buddy-backbeat&card=sim&keys=pressure-bloom&panel=buddy-play")
    expect(page.locator("#padRecState")).to_contain_text("Motion recorded",timeout=15000)
    play=page.locator("#backbeatKeysPlay")
    play.click()
    page.wait_for_function("window.hits?.length")
    before=page.evaluate("({stops, hits:hits.length})")
    fm=page.frame_locator("#fm")
    fm.get_by_role("button",name="LFO",exact=True).press("Enter")
    screen=fm.locator("[data-pad-motion]")
    expect(screen.locator("[data-motion-lane]")).to_have_count(3)
    expect(screen.locator("[data-head]")).to_have_attribute("visibility","visible")
    pos=screen.locator("[data-position]")
    expect(pos).to_have_text("6 → 6 · 75%")
    dest=fm.get_by_label("Motion destination",exact=True)
    for _ in range(3):
        dest.press("ArrowUp")
    expect(pos).to_have_text("6 → 9 · 75%")
    expect(screen).to_contain_text("SEL to swap")
    fm.get_by_role("button",name="SEL",exact=True).press("Enter")
    expect(pos).to_have_text("9 → 9 · 75%")
    page.wait_for_function("before=>hits.length>before",arg=before["hits"])
    assert page.evaluate("stops")==before["stops"],"Moving the point stopped playback"
    expect(play).to_have_text("Stop")
    expect(page.locator("#recordOrgan")).to_have_attribute("aria-pressed","false")
    fm.get_by_role("button",name="SAVE",exact=True).press("Enter")
    expect(page.locator("#status")).to_contain_text("Saved Buddy Backbeat")
    expect(play).to_have_text("Stop")
    play.click()


class PressureBloomCardTest(unittest.TestCase):
    def test_invalid_gate_and_older_writer_preserve_saved_chord(self):
        with tempfile.TemporaryDirectory() as card, running(card) as url:
            song = backbeat()
            lane = dict(length=16, notes=[dict(step=0, pitch=p, gate=7, velocity=90) for p in (60,64,67)])
            regions=[dict(loop=1,loopStart=12000,loopEnd=96000) for _ in range(4)]
            patch = [60]*11 + [50,0,100,0,0,0]
            call(url, dict(revision=0, pattern=dict(song, pressureBloom=lane,padRegions=regions,padPatch=patch,padMotion={"bloom":{"0":5,"8":86}})))
            for invalid in (patch[:-1], [101]+patch[1:], patch[:-1]+[4]):
                with self.assertRaises(HTTPError) as error:
                    call(url,dict(revision=1,pattern=dict(song,padPatch=invalid)))
                self.assertEqual(error.exception.code,400)
            for invalid in ({"bloom":{"16":50}}, {"cutoff":{"1":101}}, {"resonance":{"16":29}}, {"resonance":{"2":101}}, {"other":{"0":42}}, {"bloom":None}):
                with self.assertRaises(HTTPError) as error:
                    call(url,dict(revision=1,pattern=dict(song,padMotion=invalid)))
                self.assertEqual(error.exception.code,400)
            bad = dict(lane, notes=[dict(step=0, pitch=60, velocity=100, gate=17)])
            with self.assertRaises(HTTPError) as error:
                call(url, dict(revision=1, pattern=dict(song, pressureBloom=bad)))
            self.assertEqual(error.exception.code, 400)
            crossed=[dict(regions[0],loopEnd=1000),*regions[1:]]
            with self.assertRaises(HTTPError) as error:
                call(url, dict(revision=1,pattern=dict(song,padRegions=crossed)))
            self.assertEqual(error.exception.code,400)
            call(url, song)
            self.assertEqual(call(url)["pattern"]["pressureBloom"], lane)
            self.assertEqual(call(url)["pattern"]["padRegions"], regions)
            self.assertEqual(call(url)["pattern"]["padPatch"], patch)
            self.assertEqual(call(url)["pattern"]["padMotion"], {"bloom":{"0":5,"8":86}})


@unittest.skipUnless(os.getenv("CB_BROWSER_AFTERGLOW_TEST"), "Set CB_BROWSER_AFTERGLOW_TEST for Playwright")
class PressureBloomTest(unittest.TestCase):
    def test_fm1_presets_encoder_recalls_named_factory_patch(self):
        from playwright.sync_api import expect, sync_playwright
        take=dict(zone=0,root=60,noteStart=0,noteEnd=127,rr=0,velocity=127,name="Round Robin 1",
                  samplerate=48000,frames=288000,loop=1,loopStart=96000,loopEnd=240000,
                  file="/buddy-pads/Pressure-Bloom-C4.wav",fundamental="F261.626")
        program=dict(id="fixture-brass",name="Amber Brass",source="Installed test patch",category="Pad",
                     macros=["Attack","Decay","Sustain","Release","Cutoff","Resonance","Filter Env.","Brightness"],
                     patch=[6,35,86,56,72,19,81,91,18,39,7,50,0,0,0,0,0],takes=[take])
        with patch("song_simulator.installed_programs",return_value={program["id"]:program}), \
                tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            song=backbeat()
            song["pressureBloom"]=dict(length=16,notes=[dict(step=0,pitch=60,gate=7,velocity=100)])
            song["padMotion"]={"resonance":{"0":12,"8":75}}
            call(url,dict(revision=0,pattern=song))
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    channel=os.getenv("CB_BROWSER_CHANNEL") or None,args=["--mute-audio"]) as browser:
                page=browser.new_page()
                page.goto(url+"/?pattern=buddy-backbeat&card=sim&keys=pressure-bloom&panel=buddy-play")
                expect(page.locator("#status")).to_contain_text("revision 1",timeout=15000)
                fm=page.frame_locator("#fm")
                encoder=fm.get_by_label("Presets",exact=True)
                page.locator("#backbeatKeysPlay").click()
                expect(page.locator("#backbeatKeysPlay")).to_have_text("Stop")
                encoder.press("ArrowUp")
                title=page.locator("#buddyPlayPanel h3")
                expect(title).to_have_text("Amber Brass")
                expect(fm.locator("[data-program]")).to_have_text("Amber Brass")
                expect(page.locator("#padProgram")).to_have_value("fixture-brass")
                brightness=page.get_by_label("Buddy Play Brightness",exact=True)
                expect(brightness).to_have_value("91")
                brightness.fill("78")
                encoder.press("ArrowDown")
                expect(title).to_have_text("Pressure Bloom")
                encoder.press("ArrowUp")
                expect(brightness).to_have_value("78")
                expect(page.locator("#backbeatKeysPlay")).to_have_text("Stop")
                fm.get_by_role("button",name="SAVE",exact=True).press("Enter")
                expect(page.locator("#status")).to_contain_text("Saved Buddy Backbeat")
                page.locator("#backbeatKeysPlay").click()
                saved=call(url)["pattern"]
                self.assertEqual(saved["padPreset"],"fixture-brass")
                self.assertEqual(saved["padPatch"][7],78)
                for k in ("steps","pressureBloom","organLoop","padMotion"):
                    self.assertEqual(saved[k],song[k])
                page.reload()
                expect(page.locator("#status")).to_contain_text("revision 2",timeout=15000)
                expect(fm.locator("[data-program]")).to_have_text("Amber Brass")
                expect(brightness).to_have_value("78")

    def test_move_resonance_peak_during_playback_and_recall_without_record(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            song=backbeat()
            song["pressureBloom"]=dict(length=16,notes=[
                dict(step=step,pitch=root+n,gate=7,velocity=112)
                for step,root in ((0,60),(8,53)) for n in (0,4,7)])
            song["padMotion"]=dict(cutoff={"0":21,"4":78,"8":86,"12":26},
                                   resonance={"0":12,"4":67,"5":75,"8":44,"12":18},
                                   bloom={"0":8,"8":14,"12":92})
            call(url,dict(revision=0,pattern=song))
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    channel=os.getenv("CB_BROWSER_CHANNEL") or None,args=["--mute-audio"]) as browser:
                page=browser.new_page()
                perform_peak_move(page,url)
                saved=call(url)
                self.assertEqual(saved["revision"],2)
                expected=copy.deepcopy(song["padMotion"])
                expected["resonance"].update({"5":44,"8":75})
                self.assertEqual(saved["pattern"]["padMotion"],expected)
                for k in ("steps","pressureBloom","organLoop"):
                    self.assertEqual(saved["pattern"][k],song[k])
                page.close()
                page=browser.new_page()
                page.route("**/audio.js",observe_drums)
                page.goto(url+"/?pattern=buddy-backbeat&card=sim&keys=pressure-bloom&view=motion")
                fm=page.frame_locator("#fm")
                screen=fm.locator("[data-pad-motion]")
                expect(screen.locator("[data-position]")).to_have_text("9 → 9 · 75%",timeout=15000)
                for lane in ("cutoff","resonance","bloom"):
                    expect(screen.locator('[data-motion-lane="'+lane+'"] circle')).to_have_count(len(expected[lane]))
                page.evaluate("""async()=>{
                  const {PadEffects}=await import('/buddy-play-voice.js');
                  const attack=PadEffects.prototype.attack;
                  PadEffects.prototype.attack=function(v,...args){window.heardQ=v.filter.Q;return attack.call(this,v,...args);};
                }""")
                page.locator("#backbeatKeysPlay").click()
                page.wait_for_function("window.hits?.length && window.heardQ")
                heard=page.evaluate("""async()=>{
                  const beat=15/Number(document.querySelector('#tempo').value),actual=[];
                  for(const s of [5,8,21,24]){
                    const at=hits[0].at+(s+.7)*beat;
                    while(audioTime()<at)await new Promise(r=>setTimeout(r,4));
                    actual.push(heardQ.value);
                  }
                  return actual;
                }""")
                page.locator("#backbeatKeysPlay").click()
                for q,value in zip(heard,[44,75]*2):
                    self.assertAlmostEqual(q,.707+.17*value,delta=.2)
                self.assertEqual(call(url),saved)

    def test_macro_overdub_recalled_on_audio_clock_and_both_led_panels(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            song=backbeat()
            chords=dict(length=16,notes=[dict(step=step,pitch=root+n,gate=7,velocity=110)
                                        for step,root in ((0,60),(8,53)) for n in (0,4,7)])
            call(url,dict(revision=0,pattern=dict(song,pressureBloom=chords)))
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    channel=os.getenv("CB_BROWSER_CHANNEL") or None,args=["--mute-audio"]) as browser:
                p=browser.new_page()
                perform_motion_pass(p,url)
                first=call(url)["pattern"]["padMotion"]
                perform_motion_pass(p,url,resonance=True)
                saved=call(url)["pattern"]
                self.assertEqual({k:saved["padMotion"][k] for k in first},first)
                self.assertEqual(saved["padMotion"]["resonance"]["4"],67)
                self.assertEqual(saved["padMotion"]["resonance"]["12"],18)
                for lane,wanted in (("pressureBloom",chords),("organLoop",song["organLoop"]),("steps",song["steps"])):
                    self.assertEqual(saved[lane],wanted)
                self.assertEqual(saved["padMotion"]["cutoff"]["4"],78)
                self.assertEqual(saved["padMotion"]["bloom"]["12"],92)
                p.reload()
                expect(p.locator("#padRecState")).to_contain_text("Motion recorded",timeout=15000)
                # Observe actual voice filter and shelf AudioParams after the smoothing ramp.
                p.evaluate("""async()=>{
                  const {PadEffects}=await import('/buddy-play-voice.js');
                  const attack=PadEffects.prototype.attack;
                  PadEffects.prototype.attack=function(v,...args){
                    window.padQ=v.filter.Q;window.padFilter=v.filter.frequency;window.padShelf=this.bright.gain;
                    const meter=v.filter.context.createAnalyser();v.filter.connect(meter);window.padMeter=meter;
                    return attack.call(this,v,...args);
                  };
                }""")
                p.locator("#backbeatKeysPlay").click()
                p.wait_for_function("window.hits?.length && window.padFilter")
                frames=p.evaluate("""async()=>{
                  const beat=15/Number(document.querySelector('#tempo').value),frames=[];
                  const led=i=>document.querySelectorAll('.bp-field [data-macro-light]')[i];
                  const lcd=i=>document.getElementById('fm').contentDocument.querySelectorAll('[data-macro-light]')[i];
                  const start=hits[0].at;
                  for(const step of [4,12,20,28]){
                    while(audioTime()<start+(step+.74)*beat)await new Promise(r=>setTimeout(r,4));
                    const pcm=new Float32Array(padMeter.fftSize);padMeter.getFloatTimeDomainData(pcm);
                    const widths=[4,5,7].map(i=>+led(i).getAttribute('width'));
                    const heights=[4,5,7].map(i=>+lcd(i).getAttribute('height'));
                    frames.push([widths,heights,padFilter.value,padQ.value,padShelf.value,Math.max(...pcm)]);
                  }
                  return frames;
                }""")
                p.locator("#backbeatKeysPlay").click()
                for (widths,heights,hz,q,shelf,peak),(cut,res,bloom) in zip(frames,[(78,67,8),(26,18,92)]*2):
                    for width,height,value in zip(widths,heights,(cut,res,bloom)):
                        self.assertAlmostEqual(width,74+2.05*value,places=3)
                        self.assertAlmostEqual(height,78*(.24+.76*value/100),places=3)
                    self.assertAlmostEqual(q,.707+res*.17,delta=.15)
                    self.assertAlmostEqual(hz,80*240**(cut/100),delta=150)
                    self.assertAlmostEqual(shelf,9*bloom/100,delta=.35)
                    self.assertGreater(peak,.001)
                self.assertEqual(call(url)["pattern"],saved)


    def test_performance_panel_sound_controls_and_card_recall(self):
        from playwright.sync_api import expect, sync_playwright
        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            song=backbeat()
            call(url,song)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    channel=os.getenv("CB_BROWSER_CHANNEL") or None,args=["--mute-audio"]) as browser:
                p=browser.new_page()
                p.goto(url+"/?pattern=buddy-backbeat&card=sim&keys=pressure-bloom&panel=buddy-play")
                expect(p.locator("#status")).to_contain_text("revision 1",timeout=15000)
                panel=p.locator("#buddyPlayPanel")
                expect(panel.locator(".bp-dial")).to_have_count(11)
                expect(panel.locator(".bp-slides input")).to_have_count(2)
                expect(panel.locator(".bp-pads button")).to_have_count(4)
                fm=p.frame_locator("#fm")
                contours=".bp-field [data-macro-light] path"
                profiles=panel.locator(contours).evaluate_all("p=>p.map(e=>e.getAttribute('d'))")
                self.assertEqual(len(set(profiles)),8)
                expect(fm.locator("[data-macro-light] path")).to_have_count(8)
                self.assertEqual(fm.locator("[data-macro-light] path").evaluate_all("p=>p.map(e=>e.getAttribute('d'))"),profiles)
                expect(panel.locator(".bp-dial .bp-wheel svg")).to_have_count(11)
                panel.get_by_label("Buddy Play Cutoff",exact=True).fill("61")
                expect(p.get_by_role("slider",name="Rhythm Cutoff",exact=True)).to_have_value("61")
                expect(fm.locator("[data-control]")).to_have_text("Cutoff")
                fm.get_by_label("Cutoff fine",exact=True).press("ArrowUp")
                expect(panel.get_by_label("Buddy Play Cutoff",exact=True)).to_have_value("62")
                panel.get_by_role("button",name="Buddy Play Chorus").click()
                p.locator("#master").fill("70")
                expect(panel.get_by_label("Buddy Play Output",exact=True)).to_have_value("70")
                panel.get_by_label("Buddy Play Output",exact=True).fill("69")
                expect(p.locator("#master")).to_have_value("69")
                p.locator("#panelSave").click()
                expect(p.locator("#status")).to_contain_text("Saved Buddy Backbeat")
                restored=call(url)["pattern"]
                self.assertEqual((restored["padPatch"][4],restored["padPatch"][13],restored["master"]),(62,100,69))
                self.assertEqual(restored["organLoop"],song["organLoop"])
                p.reload()
                expect(panel.get_by_label("Buddy Play Cutoff",exact=True)).to_have_value("62",timeout=15000)
                expect(panel.get_by_label("Buddy Play Chorus")).to_have_attribute("aria-pressed","true")
                # Exercise each distinct control against a repeatable, harmonically rich note.
                # Freeze needs a loaded delay line, so engage it partway through the note.
                differences=p.evaluate("""async()=>{
                  const {bloomPlayer}=await import('/pressure-bloom.js');
                  const {defaultPatch}=await import('/buddy-play-voice.js');
                  const sr=24000,decode=new OfflineAudioContext(2,1,sr);
                  const sample=await decode.decodeAudioData(await (await fetch('/buddy-pads/Pressure-Bloom-C4.wav')).arrayBuffer());
                  async function run(i){
                    const c=new OfflineAudioContext(2,Math.round(sr*1.65),sr),player=bloomPlayer(),patch=[...defaultPatch];
                    patch[2]=58;patch[4]=48;
                    if(i>=0 && i!==16)patch[i]=i>=13?100:86;
                    player.setPatch(patch);
                    player.attack(c,c.destination,sample,'test',60,110,0);
                    player.release('test',.85);
                    if(i===16)c.suspend(.5).then(()=>{patch[16]=100;player.setPatch(patch);return c.resume();});
                    return (await c.startRendering()).getChannelData(0);
                  }
                  const ref=await run(-1),errors=[];
                  for(let i=0;i<17;i++){
                    const a=await run(i);let sum=0;
                    for(let j=0;j<a.length;j++)sum+=(a[j]-ref[j])**2;
                    errors.push(Math.sqrt(sum/a.length));
                  }
                  return errors;
                }""")
                for i,difference in enumerate(differences):
                    self.assertGreater(difference,.0001,f"control {i} produced no measurable change")

    def test_shared_loop_markers_on_held_note_and_independent_takes(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            song=backbeat()
            call(url,song)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    channel=os.getenv("CB_BROWSER_CHANNEL") or None,args=["--mute-audio"]) as browser:
                p=browser.new_page()
                p.add_init_script(OBSERVE_PAD)
                p.route("**/audio.js",observe_drums)
                p.goto(url+"/?pattern=buddy-backbeat&card=sim&keys=pressure-bloom")
                fm=p.frame_locator("#fm")
                key=fm.get_by_role("button",name="White key 5",exact=True)
                edit=fm.get_by_role("button",name="EDIT",exact=True)
                p.locator("#backbeatKeysPlay").click()
                key.click(modifiers=["Shift"])
                p.wait_for_function("padVoices.length===1 && padVoices[0].peak()>.01")
                edit.click()
                editor=fm.locator("[data-pad-editor]")
                expect(editor.locator("[data-wave]")).to_have_attribute("data-take","0")
                drift=editor.locator("[data-led-wave]").first
                expect(drift).to_have_css("animation-play-state","running")
                first_transform=drift.evaluate("el=>getComputedStyle(el).transform")
                expect(drift).not_to_have_css("transform",first_transform)
                outline=editor.locator("[data-wave]").get_attribute("d")
                glow=editor.locator("[data-glow=loopStart]")
                previous=glow.get_attribute("cx")
                fm.get_by_label("Loop start",exact=True).press("ArrowUp")
                expect(glow).not_to_have_attribute("cx",previous)
                expect(p.get_by_role("slider",name="Loop start",exact=True)).to_have_attribute("aria-valuetext","2.05 s")
                start=p.get_by_role("slider",name="Loop start",exact=True)
                start.fill("40")
                expect(editor.locator("[data-start-time]")).to_have_text("2.00 s")
                start.fill("41")
                fm.get_by_label("Loop end",exact=True).press("ArrowDown")
                expect(p.get_by_role("slider",name="Loop end",exact=True)).to_have_attribute("aria-valuetext","4.95 s")
                # Use Rhythm Length to shorten the running sustain to exactly 50 ms.
                end=p.get_by_role("slider",name="Loop end",exact=True)
                end_glow=editor.locator("[data-glow=loopEnd]")
                previous=end_glow.get_attribute("cx")
                end.fill("42")
                expect(end_glow).not_to_have_attribute("cx",previous)
                self.assertEqual(editor.locator("[data-wave]").get_attribute("d"),outline)
                expect(editor.locator("[data-end-time]")).to_have_text("2.10 s")
                self.assertEqual(p.evaluate("[padVoices[0].source.loopStart,padVoices[0].source.loopEnd]"),[2.05,2.1])
                # Measure the actual waveform: the held oscillator-free sample now repeats
                # every 50 ms. Changing two markers must not retrigger the note.
                p.evaluate("padVoices[0].meter.fftSize=8192")
                p.wait_for_function("""() => {
                    const v=padVoices[0],a=new Float32Array(8192);v.meter.getFloatTimeDomainData(a);
                    const lag=Math.round(.05*v.source.context.sampleRate);
                    let error=0,signal=0;
                    for(let i=lag;i<a.length;i++){error+=(a[i]-a[i-lag])**2;signal+=a[i]**2;}
                    return signal>1 && error/signal<.003;
                }""",timeout=10000)
                self.assertEqual(p.evaluate("padVoices.length"),1)
                self.assertGreaterEqual(p.evaluate("hits.filter(h=>h.lane===1).length"),2)
                # Slide the same held source to each boundary. The rightmost position
                # leaves exactly one loop width before the end of the six-second take.
                move=p.get_by_role("slider",name="Move loop",exact=True)
                for position,start_time,end_time in [("119","5.95 s","6.00 s"),("0","0.00 s","0.05 s")]:
                    move.fill(position)
                    expect(editor.locator("[data-start-time]")).to_have_text(start_time)
                    expect(editor.locator("[data-end-time]")).to_have_text(end_time)
                move.fill("42")
                fm.get_by_label("Move loop",exact=True).press("ArrowUp")
                expect(move).to_have_attribute("aria-valuetext","2.15 s")
                expect(editor.locator("[data-end-time]")).to_have_text("2.20 s")
                self.assertEqual(p.evaluate("[padVoices.length,padVoices[0].source.loopStart,padVoices[0].source.loopEnd]"),[1,2.15,2.2])
                expect(p.locator("#play")).to_have_attribute("aria-label","Stop")
                p.locator("#padTake").select_option("3")
                expect(editor.locator("[data-zone]")).to_contain_text("Root 72")
                expect(editor.locator("[data-wave]")).to_have_attribute("data-take","3")
                p.locator("#padLoopToggle").click()
                expect(editor.locator("[data-start]")).to_be_hidden()
                expect(end).to_be_disabled()
                expect(move).to_be_disabled()
                self.assertTrue(p.evaluate("padVoices[0].source.loop"))
                p.locator("#padTake").select_option("0")
                expect(editor.locator("[data-start-time]")).to_have_text("2.15 s")
                key.click()
                p.wait_for_function("padVoices[0].ended")
                expect(drift).to_have_css("animation-play-state","paused")
                edit.click()
                key.click(modifiers=["Shift"])
                perf_wave=fm.locator("[data-buddy-play] [data-led-wave]").first
                expect(perf_wave).to_have_css("animation-play-state","running")
                p.emulate_media(reduced_motion="reduce")
                expect(perf_wave).to_have_css("animation-name","none")
                edit.click()
                expect(editor.locator("[data-wave]")).to_have_attribute("data-take","1")
                expect(drift).to_have_css("animation-name","none")
                key.click()
                p.locator("#backbeatKeysPlay").click()
                p.locator("#panelSave").click()
                expect(p.locator("#status")).to_contain_text("Saved Buddy Backbeat")
                saved=call(url)["pattern"]
                self.assertEqual(saved["steps"],song["steps"])
                self.assertEqual(saved["tracks"],song["tracks"])
                self.assertEqual(saved["padRegions"][0],dict(loop=1,loopStart=103200,loopEnd=105600))
                self.assertEqual(saved["padRegions"][1:3],[dict(loop=1,loopStart=96000,loopEnd=240000)]*2)
                self.assertEqual(saved["padRegions"][3]["loop"],0)
                p.reload()
                expect(p.locator("#status")).to_contain_text("revision 2",timeout=15000)
                edit.click()
                expect(fm.locator("[data-start-time]")).to_have_text("2.15 s")
                expect(fm.locator("[data-end-time]")).to_have_text("2.20 s")

    def test_record_save_and_hear_both_chords_after_cold_reload(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            song = backbeat()
            call(url, song)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()
                record_two_chords(page, url)
                saved = call(url)["pattern"]
                for field in ("steps","tracks","organLoop"):
                    self.assertEqual(saved[field], song[field])
                notes = saved["pressureBloom"]["notes"]
                expected = {(0,60,6),(0,64,3),(0,67,6),(8,53,6),(8,62,3),(8,65,6)}
                self.assertEqual({(n["step"],n["pitch"],n["gate"]) for n in notes}, expected)
                page.reload()
                expect(page.locator("#padRecState")).to_have_text("6 pad notes")
                screen=page.frame_locator("#fm").locator("[data-buddy-play]")
                expect(screen.locator("[data-status]")).to_have_text("READY")
                page.locator("#backbeatKeysPlay").click()
                expect(screen.locator("[data-pitches]")).to_contain_text("C4")
                expect(screen.locator("[data-pitches]")).to_contain_text("F3")
                page.locator("#backbeatKeysPlay").click()
                page.locator("#keySound").select_option("project")
                expect(screen).to_have_count(0)
                page.reload()
                expect(page.locator("#padRecState")).to_have_text("6 pad notes")
                page.locator("#keySound").select_option("project")
                page.locator("#backbeatKeysPlay").click()
                page.wait_for_function("padVoices.length>=12 && padVoices.slice(9,12).every(v=>v.peak()>.01)")
                actual = page.evaluate("""padVoices.slice(0,12).map(v=>[
                  Math.round((v.at-hits[0].at)/.15),Math.round(60+12*Math.log2(v.rate))])""")
                expected_loop = sorted((step,pitch) for step,pitch,_ in expected)
                self.assertEqual(sorted(map(tuple, actual)), expected_loop+[(s+16,p) for s,p in expected_loop])
                self.assertGreaterEqual(page.evaluate("hits.filter(h=>h.lane===1).length"), 3)
                page.locator("#backbeatKeysPlay").click()

    def test_held_chord_and_key_release_over_saved_backbeat(self):
        from playwright.sync_api import expect, sync_playwright

        with tempfile.TemporaryDirectory() as card, running(card) as url, sync_playwright() as pw:
            call(url, backbeat())
            saved = call(url)
            with pw.chromium.launch(executable_path=os.getenv("CB_BROWSER_EXECUTABLE") or None,
                                    channel=os.getenv("CB_BROWSER_CHANNEL") or None,
                                    args=["--mute-audio"]) as browser:
                page = browser.new_page()
                page.route("**/audio.js", observe_drums)
                page.add_init_script(OBSERVE_PAD)
                pending = []
                page.route("**/Pressure-Bloom-C4.wav", lambda route: pending.append(route))
                page.goto(url + "/?pattern=buddy-backbeat&card=sim&keys=pressure-bloom")
                keys = page.frame_locator("#fm")
                chord = [keys.get_by_role("button", name=f"White key {n}", exact=True) for n in (5, 7, 9)]
                transport = page.locator("#backbeatKeysPlay")
                expect(page.locator("#keySound")).to_have_value("pressure-bloom")
                expect(page.locator("#status")).to_contain_text("revision 1")
                transport.click()
                page.wait_for_function("window.hits?.length")
                # Release during the first fetch. Completing the download must not sound a ghost note.
                chord[0].dispatch_event("keydown", {"key": "Enter"})
                for _ in range(100):
                    if pending:
                        break
                    page.wait_for_timeout(20)
                self.assertEqual(len(pending), 1)
                chord[0].dispatch_event("keyup", {"key": "Enter"})
                pending[0].continue_()
                for key in chord:
                    key.dispatch_event("keydown", {"key": "Enter"})
                page.wait_for_function("padVoices.length===3 && padVoices.every(v=>v.peak()>.01)")
                for actual, semitones in zip(page.evaluate("padVoices.map(v=>v.rate)"), (0, 4, 7)):
                    self.assertAlmostEqual(actual, 2**(semitones/12), places=5)
                screen=keys.locator("[data-buddy-play]")
                expect(screen.locator("[data-pitches]")).to_have_text("C4 E4 G4")
                chord[1].dispatch_event("keyup", {"key": "Enter"})
                expect(screen.locator("[data-pitches]")).to_have_text("C4 G4")
                page.wait_for_function("padVoices[1].ended && audioTime()>hits[0].at+6.2")
                self.assertEqual(page.evaluate("padVoices.map(v=>!v.ended && v.peak()>.01)"), [True, False, True])
                self.assertGreater(page.evaluate("hits.filter(h=>h.lane===1).length"), 3)
                for key in (chord[0], chord[2]):
                    key.dispatch_event("keyup", {"key": "Enter"})
                page.wait_for_function("padVoices.every(v=>v.ended)")
                transport.focus()
                for char in "adg":
                    page.keyboard.down(char)
                page.wait_for_function("padVoices.length===6 && padVoices.slice(3).every(v=>v.peak()>.01)")
                for char in "adg":
                    page.keyboard.up(char)
                page.wait_for_function("padVoices.every(v=>v.ended)")
                expect(transport).to_have_text("Stop")
                transport.click()
                expect(transport).to_have_text("Play")
                self.assertEqual(call(url), saved)
