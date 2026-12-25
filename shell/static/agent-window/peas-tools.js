// The tools of a PEAS agent (shell/peas_tools.py): one group for each place that they come from, with ticks that are on or off.
// A tick can have a warning. It shows under its group while the student turns the tick on, and it is there one time for all ticks
// with the same one. The ticked tools run without a question (docs/adr/0014), so this is before 儲存.
// A setting of agent.js. Its changes are {id of a tick: true or false}, only of the ticks that the student changed.
function makePeasTools({groups, note}){
  const ticks = (groups || []).flatMap(one => one.ticks), boxes = {}, warnings = [];
  const begin = Object.fromEntries(ticks.map(one => [one.id, one.on])), now = {...begin};
  const part = {canChange: groups !== null, onChange: null};
  const nameOf = id => (ticks.find(one => one.id === id) || {name: id}).name;

  function drawWarnings(group){
    const place = el("div", {role: "status"});
    warnings.push(() => place.replaceChildren(...[...new Set(group.ticks.filter(one => one.warning && now[one.id] && !begin[one.id]).map(one => one.warning))]
      .map(text => el("p", {class: "careful"}, text))));
    return place;
  }
  const showWarnings = () => warnings.forEach(show => show());

  function drawTick(one){
    const box = boxes[one.id] = el("input", {type: "checkbox", onchange: () => {
      now[one.id] = box.checked;
      showWarnings();
      if (part.onChange) part.onChange();
    }});
    box.checked = one.on;
    return el("label", {class: "tool"}, box, el("span", {}, one.name, ...(one.about ? [el("small", {}, one.about)] : [])));
  }

  const element = el("div", {class: "part"}, el("h2", {}, "工具"), ...(note ? [el("p", {}, note)] : []),
    ...(groups || []).map(one => el("div", {class: "group", role: "group", "aria-label": one.name},
      el("div", {class: "grouphead"}, el("h3", {}, one.name)), ...(one.note ? [el("p", {}, one.note)] : []),
      el("div", {class: "ticks"}, ...one.ticks.map(drawTick)), drawWarnings(one))));
  if (!groups) return Object.assign(part, {element});

  const line = (id, on, mark) => el("p", {}, `${nameOf(id)}：`, mark ? el("mark", {}, on ? "開" : "關") : on ? "開" : "關");
  return Object.assign(part, {
    element,
    lock(on){ for (const box of Object.values(boxes)) box.disabled = on; },
    changed: () => Object.keys(now).some(id => now[id] !== begin[id]),
    changes: () => Object.fromEntries(Object.entries(now).filter(([id, on]) => on !== begin[id])),
    start: () => ({...begin}),
    take(values){
      for (const id in values) if (id in now) now[id] = boxes[id].checked = values[id];
      showWarnings();
    },
    split(mine){
      const some = fits => { const found = Object.entries(mine).filter(([id]) => fits(id)); return found.length ? Object.fromEntries(found) : null; };
      return [some(id => id in begin), some(id => !(id in begin))];
    },
    tell: mine => Object.entries(mine).map(([id, on]) => `${nameOf(id)}：${on ? "開" : "關"}`),
    sides(mine = {}, before = {}){
      const found = Object.keys(now).filter(id => id in mine ? mine[id] !== now[id] : id in before && before[id] !== now[id]);
      return found.length ? [found.map(id => line(id, id in mine ? mine[id] : now[id], id in mine)), found.map(id => line(id, now[id], id in mine))] : null;
    },
  });
}
