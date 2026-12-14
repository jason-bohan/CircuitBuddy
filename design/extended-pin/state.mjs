// Design harness only. No Web MIDI, audio, project persistence, or device writes.
export const demoSong = {
  id: "night-shift", name: "Night Shift", tempo: 108, steps: 32,
  tracks: [
    {id: "kick", name: "Kick", engine: "Sample", color: "#ffac83", notes: [[0,36,1],[6,36,1],[8,36,1],[14,36,1],[16,36,1],[22,36,1],[24,36,1],[30,36,1]]},
    {id: "bass", name: "Bass", engine: "Mono", color: "#82e4cd", notes: [[0,48,4],[5,48,2],[8,55,3],[12,53,3],[16,48,5],[22,51,2],[24,55,3],[28,46,4]]},
    {id: "organ", name: "Organ", engine: "Tonewheel", color: "#c8a6ff", notes: [[1,55,6],[1,60,6],[1,63,6],[9,57,6],[9,60,6],[9,65,6],[17,55,6],[17,60,6],[17,63,6],[25,55,6],[25,58,6],[25,62,6]]},
  ],
};

export function createDisplayDemo(song = demoSong) {
  let score = structuredClone(song), track = score.tracks[0]?.id, step = 0, playing = true;
  let trimOut = 230, visualizer = false, connected = true, fresh = false, snapshot, pin = {song: song.id, track: "bass"};
  let surface = "roll";
  function publish() {
    if (connected) { snapshot = {score, track, step, playing}; fresh = true; }
  }
  publish();
  return {
    edit(id) { if (!visualizer && score.tracks.some(t => t.id === id)) track = id; },
    trimKick(ms) {
      if(visualizer || track !== "kick" || !Number.isFinite(ms)) return false;
      trimOut=Math.max(25,Math.min(230,Math.round(ms)));return true;
    },
    toggleVisualizer() { visualizer = !visualizer; },
    togglePlay() { playing = !playing; },
    advance() { if (playing) step = (step + 1) % score.steps; },
    connect(value) { if (connected !== value) { connected = value; fresh = false; } },
    publish,
    chooseSurface(id) {
      if (!fresh || !["roll", "mixer"].includes(id)) return false;
      surface = id;
      return true;
    },
    chooseMonitor(id) {
      if (!fresh) return;
      if (id === null) pin = null;
      else if (snapshot.score.tracks.some(t => t.id === id)) pin = {song: snapshot.score.id, track: id};
    },
    load(next) { score = structuredClone(next); track = score.tracks[0]?.id; step = 0; trimOut = 230; },
    view() {
      const selected = score.tracks.find(t => t.id === track);
      const monitored = (!pin || pin.song === snapshot.score.id) ?
        snapshot.score.tracks.find(t => t.id === (pin?.track ?? snapshot.track)) : undefined;
      return {
        local: {selected, screen: visualizer ? "Visualizer" : selected?.id === "kick" ? "Kick Trim" : selected?.name, step, playing, trimOut},
        monitor: {...snapshot, monitored, pin, connected, fresh, surface},
      };
    },
  };
}
