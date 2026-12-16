export const menus = {
  engines: {
    title: "Engines",
    caption: "FM-1 synth",
    items: [
      ["WTS", "Wave Table Synth", "Shapes table · Hold a chord and sweep Scan from sine to square."],
      ["Rayon", "FM", "Brightness · Ratio · Edge · Tine"],
      ["Knit", "Subtractive", "Wave · Detune · Voices · Width"],
      ["Organ", "Tonewheel organ", "Hold a chord. Turn Stops for a new registration and Rotor to bring the cabinet up to speed."],
      ["Rings", "Plucked resonator", "Str pluck · Play the keys or edit chords and note gates in the piano roll."],
    ],
  },
  inserts: {
    title: "FM-1 inserts", caption: "Before the Rhythm input",
    items: [
      ["Rackverb", "Reverb preview", "Workshop reference · a gated room on the FM-1 sound."],
      ["Juno chorus", "Stereo chorus", "Hold a key and switch between modes I, II and I+II. Tone darkens or brightens the delayed sound."],
      ["Tape FX", "WTS insert", "Hold WTS keys and blend in tape drive, wow and flutter before the chorus."],
      ["Unison", "WTS stereo doubler", "Hold a WTS chord and adjust Mix to hear two modulated delay taps. Rhythm drums are unchanged."],
    ],
  },
  effects: {
    title: "Effects",
    caption: "Rhythm master · web demo",
    items: [
      ["Bypass", "Dry", "Hear the master without a Grid FX effect."],
      ["Beat Repeat", "Stutter", "Repeat a short slice of the master in time.",39],
      ["Reverser", "Reverse", "Play recent slices of the mix backwards.",42],
      ["Gater", "Gate", "Chop the master into rhythmic pulses.",44],
      ["Auto Filter", "Sweep", "Sweep a low-pass filter across the mix.",46],
      ["Digitiser", "Lo-fi", "Reduce bit depth and sample rate.",53],
      ["Phaser", "Modulation", "Sweep phase cancellations through the mix.",56],
      ["Vinyl", "Texture", "Add pitch wobble and surface crackle.",60],
    ],
  },
};
