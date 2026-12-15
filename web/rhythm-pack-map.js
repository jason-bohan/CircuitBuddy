// Read-only UI state. Directory IDs and settings pack IDs use the same
// zero-based slots; only the caption is one-based. Nothing here sends MIDI.
const validSlot = id => Number.isInteger(id) && id >= 0 && id < 32;

export function rhythmPackMap() {
  let directory = new Map(), slots = [], visible = false;
  let active = null, highlighted = null;

  function chooseInitial() {
    highlighted = directory.has(active) ? active : slots[0] ?? null;
  }

  return {
    open() {
      if (!visible) {
        visible = true;
        chooseInitial();
      }
    },
    close() {
      visible = false;
      highlighted = null;
    },
    reset() {
      visible = false;
      active = highlighted = null;
      directory.clear();
      slots = [];
    },
    setDirectory(rows) {
      if (!Array.isArray(rows)) return false;
      const next = new Map();
      for (const row of rows) {
        if (!validSlot(row?.id) || next.has(row.id) ||
            typeof row.name !== "string" || !row.name.trim() ||
            /[\x00-\x1f\x7f]/.test(row.name)) return false;
        next.set(row.id, row.name);
      }
      directory = next;
      slots = [...next.keys()].sort((a, b) => a - b);
      if (visible && !directory.has(highlighted)) chooseInitial();
      return true;
    },
    setActive(id) {
      // Null means disconnected, failed read or otherwise unknown. A valid
      // status can precede the catalogue, so retain its exact slot even then.
      active = validSlot(id) ? id : null;
      if (visible && highlighted === null) chooseInitial();
    },
    move(source, direction) {
      if (!visible || !slots.length || !["fm1-select", "rhythm-knob-2"].includes(source) ||
          (direction !== -1 && direction !== 1)) return false;
      const index = slots.indexOf(highlighted);
      const next = slots[(index + direction + slots.length) % slots.length];
      if (next === highlighted) return false;
      highlighted = next;
      return true;
    },
    snapshot() {
      return {
        open: visible, active, highlighted,
        pads: Array.from({length: 32}, (_, id) => ({
          pad: id + 1, name: directory.get(id) ?? null,
          active: id === active, highlighted: id === highlighted,
        })),
      };
    },
  };
}
