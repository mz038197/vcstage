// The lights: a small dot that shows a state (style.css .light), and its text for the mouse and the keyboard.
// The text is the aria-label of the light, so a screen reader reads the same words.

// id: the light keeps it in a new render, so the keyboard stays on the light of the same tool (keepFocus).
// isStop: Tab goes to the light. In the list of step 2 it goes only to the name, and the name shows the text too.
const light = (id, look, say, isStop = true) =>
  `<span class="light ${look}" id="light-${id}" role="img"${isStop ? ` tabindex="0"` : ""} aria-label="${esc(say)}"><i></i></span>`;

// Each animation counts from the same moment. So all lights breathe together, and a new render does not start them again.
function breatheTogether(){
  for (const one of document.getAnimations()) if (one.animationName === "glow") one.startTime = 0;
}

// at: what the mouse or the keyboard is on. The text opens at the left, over the stage, so it covers no row and no button.
// A name that is too long for its row is in the text too.
function showTip(at){
  const tip = document.getElementById("tip"), row = at?.closest?.(".authlist li, .agents li");
  const lamp = row?.querySelector(".light"), name = row?.querySelector(".authname, .who");
  const isCut = !!name && name.scrollWidth > name.clientWidth;
  const onName = !!name && (name.matches(".who") ? name.contains(at) : isCut && at === name);
  tip.hidden = !row || !(lamp.contains(at) || onName);
  if (tip.hidden) return false;
  tip.textContent = lamp.getAttribute("aria-label") + (isCut ? `\n${name.textContent}` : "");
  const box = lamp.getBoundingClientRect();
  tip.style.left = `${Math.max(6, box.left - tip.offsetWidth - 6)}px`;
  tip.style.top = `${Math.max(6, box.top + box.height / 2 - tip.offsetHeight / 2)}px`;
  return true;
}
const hideTip = () => { document.getElementById("tip").hidden = true; };

function wireLights(){
  // The light or the name with the keyboard, when the student can see it: a scroll can move it out of the 連線設定.
  const withKeyboard = () => {
    const at = document.activeElement;
    if (!at?.matches(".light:focus-visible, .agents .who:focus-visible")) return null;
    const box = at.getBoundingClientRect();
    return at.contains(document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2)) ? at : null;
  };
  document.addEventListener("mouseover", ev => { if (!showTip(ev.target)) showTip(withKeyboard()); });
  document.addEventListener("focusin", () => showTip(withKeyboard()));
  document.addEventListener("focusout", hideTip);
  document.addEventListener("scroll", () => showTip(withKeyboard()), true);
  document.addEventListener("keydown", ev => { if (ev.key === "Escape") hideTip(); });
}
