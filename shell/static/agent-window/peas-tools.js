// The tools of a PEAS agent (shell/peas_tools.py): one group for each place that they come from, with ticks that are on or off.
// A tick can have a warning. It shows under its group while the student turns the tick on, and it is there one time for all ticks
// with the same one. The ticked tools run without a question (docs/adr/0014), so this is before 儲存.
// A setting of agent.js. Its changes are {id of a tick: true or false}, only of the ticks that the student changed.
// A group with a warning shows it while a tick of it is on. When the student did not agree on this computer yet, a new tick
// needs that first, and the changes have agree: true.
// The Skill line is only text (docs/adr/0019): it has no tick, and it is no change of the student. It is there also without groups.
const AGREE = "我看過了，我同意";
function makePeasTools({groups, note, skills}){
  const ticks = (groups || []).flatMap(one => one.ticks), boxes = {}, warnings = [];
  const begin = Object.fromEntries(ticks.map(one => [one.id, one.on])), now = {...begin}, folds = [];
  const part = {canChange: groups !== null, onChange: null};
  const nameOf = id => id === "agree" ? AGREE : (ticks.find(one => one.id === id) || {name: id}).name;
  const careful = (groups || []).find(one => one.warning), asks = !!careful && !careful.warning.agreed;
  const isOn = () => careful.ticks.some(one => now[one.id]), agrees = () => asks && agree.checked && isOn();
  let agree = null;   // the box of the agreement

  function drawAgreement(){
    if (asks) agree = el("input", {type: "checkbox", onchange: () => { if (part.onChange) part.onChange(); }});
    const warning = el("div", {class: "careful"}, el("p", {}, careful.warning.text),
      ...(asks ? [el("label", {class: "tool"}, agree, el("span", {}, AGREE))] : []));
    warnings.push(() => { warning.hidden = !isOn(); });
    warning.hidden = !isOn();
    return warning;
  }

  function drawWarnings(group){
    const place = el("div", {role: "status"});
    warnings.push(() => place.replaceChildren(...[...new Set(group.ticks.filter(one => one.warning && now[one.id] && !begin[one.id]).map(one => one.warning))]
      .map(text => el("p", {class: "careful"}, text))));
    return place;
  }
  const showWarnings = () => warnings.forEach(show => show());   // and the counts

  function drawGroup(one){
    const fold = makeFold(one.name, one.name, !!one.note || one === careful && asks && isOn(), ...(one.note ? [el("p", {}, one.note)] : []),
      el("div", {class: "ticks"}, ...one.ticks.map(drawTick)), ...(one === careful ? [drawAgreement()] : []), drawWarnings(one));
    const count = () => fold.count(tickedCount(one.ticks.filter(tick => now[tick.id]).length));
    folds.push(fold.button);
    warnings.push(count);
    count();
    return fold.element;
  }

  function drawTick(one){
    const box = boxes[one.id] = el("input", {type: "checkbox", onchange: () => {
      now[one.id] = box.checked;
      showWarnings();
      if (part.onChange) part.onChange();
    }});
    box.checked = one.on;
    return el("label", {class: "tool"}, box, el("span", {}, one.name, ...(one.about ? [el("small", {}, one.about)] : [])));
  }

  function drawSkills({names, broken, note}){
    const parts = [...(names.length ? [names.join("、")] : []),
      ...broken.map(one => el("span", {class: "broken"}, `${one.name} 不能用：${one.reason}`)), ...(note ? [note] : [])];
    return el("p", {class: "skills"}, el("b", {}, "Skill"), "：", ...parts.flatMap((part, n) => n ? ["；", part] : [part]));
  }

  const element = el("div", {class: "part"}, el("h2", {}, "工具"), ...(note ? [el("p", {}, note)] : []), drawSkills(skills),
    ...(groups || []).map(drawGroup));
  if (!groups) return Object.assign(part, {element});

  const line = (id, on, mark) => el("p", {}, `${nameOf(id)}：`, mark ? el("mark", {}, on ? "開" : "關") : on ? "開" : "關");
  return Object.assign(part, {
    element,
    lock(on){ for (const box of [...Object.values(boxes), ...folds]) box.disabled = on; if (asks) agree.disabled = on; },
    changed: () => Object.keys(now).some(id => now[id] !== begin[id]) || agrees(),
    lacks: () => asks && !agrees() && careful.ticks.some(one => now[one.id] && !begin[one.id]) ? `還沒有同意「${careful.name}」的警告` : "",
    changes: () => ({...Object.fromEntries(Object.entries(now).filter(([id, on]) => on !== begin[id])), ...(agrees() ? {agree: true} : {})}),
    start: () => ({...begin}),
    take(values){
      for (const id in values) if (id in now) now[id] = boxes[id].checked = values[id];
      if (asks && values.agree) agree.checked = true;
      showWarnings();
    },
    split(mine){
      const some = fits => { const found = Object.entries(mine).filter(([id]) => fits(id)); return found.length ? Object.fromEntries(found) : null; };
      const can = id => id in begin || (id === "agree" && !!careful);
      return [some(can), some(id => !can(id))];
    },
    tell: mine => Object.entries(mine).map(([id, on]) => `${nameOf(id)}：${on ? "開" : "關"}`),
    sides(mine = {}, before = {}){
      const found = Object.keys(now).filter(id => id in mine ? mine[id] !== now[id] : id in before && before[id] !== now[id]);
      if (asks && mine.agree) found.push("agree");
      return found.length ? [found.map(id => line(id, id in mine ? mine[id] : now[id], id in mine)), found.map(id => line(id, now[id], id in mine))] : null;
    },
  });
}
