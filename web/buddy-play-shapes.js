// Profile lines in knob order, in a 100 × 100 field. The first eight also
// close against the baseline to illuminate the perforated panel.
const profiles=[
  "M0 100 Q32 98 78 8 Q81 3 84 8 L100 100",                 // Attack
  "M0 100 L12 5 C28 36 39 81 100 93",                       // Decay
  "M0 100 Q8 25 18 25 H82 Q92 25 100 100",                 // Sustain
  "M0 100 V9 C18 9 20 20 27 41 S56 89 100 99",             // Release
  "M0 100 V14 H42 C59 14 62 25 69 47 S85 91 100 98",       // Cutoff
  "M0 100 C29 96 36 85 44 35 Q50 -15 56 35 C63 86 73 96 100 100", // Resonance
  "M0 100 Q15 92 31 8 Q35 1 39 12 C50 44 55 64 73 68 L100 75", // Filter Env.
  "M0 100 Q9 50 28 61 Q35 25 48 40 Q66 -21 78 29 Q97 40 100 100", // Bloom
  "M3 96 V6 M20 96 V27 M37 96 V43 M54 96 V56 M71 96 V72 M88 96 V81", // Reverb
  "M1 97 V8 H15 V97 M39 97 V34 H53 V97 M76 97 V63 H90 V97",        // Delay
  "M2 98 L50 37 Q55 31 61 29 L98 18",                      // Compressor
];

export function knobGlyph(i){
  return `<svg viewBox="-4 -5 108 110" aria-hidden="true"><path d="${profiles[i]}" fill="none" stroke="currentColor" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
}

export function macroLight(i,color){
  return `<svg data-macro-light="" viewBox="0 0 100 100" preserveAspectRatio="none" opacity=".8"><path fill="${color}" d="${profiles[i]} L100 100 Z"/></svg>`;
}

export function sizeMacroLight(light,value,cx,base,spacing,maxHeight){
  if(light.dataset.level===String(value))return;
  light.dataset.level=value;
  const width=spacing*(.74+2.05*value/100),height=maxHeight*(.24+.76*value/100);
  light.setAttribute("x",cx-width/2);
  light.setAttribute("y",base-height);
  light.setAttribute("width",width);
  light.setAttribute("height",height);
}
