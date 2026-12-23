import {bindHeldButton} from "./rhythm-gestures.js";

const sections = ["Verse", "Fill"];

export function bindCuePads({button, shortcut, status, onChoose, onTap, onChange, onModifiedPress}) {
  let held = false, latched = false, used = false, modified = false;
  let firstPad;
  const active = () => held || latched;
  const decorated = new Map();
  for (const control of [button, shortcut]) {
    control.setAttribute("aria-pressed", "false");
    if (status.id) control.setAttribute("aria-describedby", status.id);
  }

  function restorePads() {
    for (const [pad, saved] of decorated) {
      for (const [name, value] of saved.attributes) {
        if (value === null) pad.removeAttribute(name);
        else pad.setAttribute(name, value);
      }
      delete pad.dataset.cueSection;
      delete pad.dataset.cueState;
      delete pad.dataset.cueBeat;
    }
    decorated.clear();
  }

  function changed() {
    if (!active()) restorePads();
    shortcut.setAttribute("aria-pressed", String(latched));
    button.setAttribute("aria-pressed", String(held));
    onChange();
  }

  const releaseButton = bindHeldButton(button, {
    press(event) {
      if(onModifiedPress?.(event)){
        modified=true;
        if(latched){latched=false;changed();}
        return;
      }
      held = true; latched = false; used = false; changed();
    },
    release(cancelled) {
      if(modified){modified=false;return;}
      held = false;
      changed();
      if (!cancelled && !used) onTap();
    },
  });
  shortcut.addEventListener("click", event => {
    if (held||modified) return;
    latched = !latched;
    changed();
    if (latched && event.detail === 0) firstPad?.focus();
  });
  function cancel() {
    if (held||modified) releaseButton();
    else if (latched) { latched = false; changed(); }
  }

  function consume(index) {
    if (!active()) return false;
    if (sections[index]) {
      used = true;
      if (latched) { latched = false; changed(); }
      onChoose(sections[index]);
    }
    return true;
  }

  function paint(pads, live, pending, beatOn = true, running = true) {
    const next = pending?.section ?? pending;
    firstPad = pads[0];
    button.toggleAttribute("data-cue-pending", Boolean(next));
    button.toggleAttribute("data-cue-beat", Boolean(next && beatOn));
    let message = "Live: " + live;
    const returning = live === "Fill" && next === "Verse";
    if (next) message += " · Next: " + next + (returning ? " (automatic)" : "");
    if (!running) message += " · Press Play to cue a section";
    else if (active() && !returning) message += next ? " · Tap either section to cancel" :
      " · Pad 1 Verse · Pad 2 Fill for one bar";
    if (status.textContent !== message) status.textContent = message;
    if (!active()) return;

    pads.forEach((pad, index) => {
      const section = sections[index];
      let saved = decorated.get(pad);
      // The step grid refreshes labels while playing. Keep the latest ordinary
      // attributes so closing the overlay restores the current page and step.
      if (!saved || (section && pad.getAttribute("aria-label") !== saved.label)) {
        const names = section ? ["title", "aria-label", "aria-pressed"] : ["aria-disabled"];
        saved = {attributes: names.map(name => [name, pad.getAttribute(name)])};
        decorated.set(pad, saved);
      }
      if (!section) { pad.setAttribute("aria-disabled", "true"); return; }
      const state = section === live ? "live" : section === next ? "pending" : "available";
      const action = returning ? "Verse returns automatically" : next ? "Tap to cancel " + next :
        !running ? "Press Play to cue" : state === "live" ? "" : "Cue for next bar";
      const label = [section, state === "live" ? "Live" : state === "pending" ? "Queued" : "", action].filter(Boolean).join(" · ");
      saved.label = label;
      pad.dataset.cueSection = section;
      pad.dataset.cueState = state;
      pad.toggleAttribute("data-cue-beat", Boolean(state === "pending" && beatOn));
      pad.setAttribute("aria-pressed", String(state === "live"));
      pad.setAttribute("aria-label", label);
      pad.title = label;
    });
  }
  return {active, consume, paint, cancel};
}
