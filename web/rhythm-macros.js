// Preserve the stored 0–127 Tune byte while representing the stock lab's
// ±1 octave as 120 twenty-cent steps. Both endpoints and center are exact.
export const stockTuneStep = value => Math.round((value-64)*60/(value<64?64:63));
export const stockTuneByte = step => 64+Math.round(step*(step<0?64:63)/60);
export const sampleTuneRate = (value,stock=false) =>
  2**(stock?stockTuneStep(value)/60:(value-64)/64);

// One Shot approximation: left of center fades out, right fades in, and
// center leaves the recorded envelope alone. Tune changes buffer playback time,
// so ramp against the audible duration rather than the unpitched buffer span.
export function setOneShotSlope(gain, slope, level, start, seconds) {
  if (slope === 64 || !level || seconds <= 0) {
    gain.setValueAtTime(level, start);
  } else if (slope < 64) {
    const fadeSeconds = seconds * (64 - slope) / 64;
    gain.setValueAtTime(level, start);
    if (slope !== 0) gain.setValueAtTime(level, start + (seconds - fadeSeconds));
    gain.linearRampToValueAtTime(0, start + seconds);
  } else {
    gain.setValueAtTime(0, start);
    gain.linearRampToValueAtTime(level, start + seconds * (slope - 64) / 63);
  }
}
