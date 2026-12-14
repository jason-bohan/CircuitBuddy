const engines = [["303", "303"], ["formant", "Formant"], ["rings", "Rings"], ["fm", "FM"]];
const track = value => Number.isInteger(value) && value >= 1 && value <= 8 ? value : null;

// The caller supplies verified pack identity (or a clearly labeled demo fixture).
// A Buddy assignment is a logical track, not a second running Rhythm synth.
export function rhythmEngineChoices({ loaded, assignedTrack, selectedTrack } = {}) {
    const current = engines.find(([id]) => id === loaded);
    const assigned = current ? track(assignedTrack) : null;
    const limit = "Only one Arrhythmia engine can be active.";
    const message = current
        ? current[1] + " is loaded on the Rhythm. " +
          (assigned === null ? "No Buddy assignment shown. " : "Assigned to Buddy Track " + assigned + ". ") +
          limit + " To use another, change the pack’s engine choice and reload the pack."
        : "The Rhythm pack’s engine hasn’t been verified. " + limit;
    return {
        loaded: current?.[1] ?? null,
        assignedTrack: assigned,
        selectedTrack: track(selectedTrack),
        message,
        rows: engines.map(([id, label]) => ({ id, label, available: id === current?.[0] })),
    };
}
