// The model of a PEAS agent (shell/peas_model.py). A setting of agent.js. The list follows the class session of the router: only
// 自動, or the models that the teacher opened. There is no provider, and a model that is not open has no name here.
// open: [{id, name}]. The id of 自動 is null, which is also "no choice". note: why there is no list.
const NO_CHOICE = "none";   // the value of the option that nobody can choose

function makePeasModel({chosen, open, note}){
  const isOpen = id => open.some(one => one.id === id);
  const textOf = id => isOpen(id) ? open.find(one => one.id === id).name : id === null ? "還沒有選" : "這堂課沒有開放的模型";
  const twoSides = texts => texts.map(one => [el("p", {}, "模型：\n", one)]);
  let now = chosen;
  const part = {canChange: open.length > 0, onChange: null};
  const option = (value, text) => el("option", {value}, text);
  const warning = el("p", {role: "status"});
  const select = part.canChange && el("select", {id: "model", "aria-label": "模型", onchange: () => {
    now = select.value === "" ? null : select.value;
    draw();
    if (part.onChange) part.onChange();
  }});

  function draw(){
    const first = option(NO_CHOICE, now === null ? `還沒有選，現在用 ${open[0].name}` : "請重選一個");
    first.disabled = true;
    select.replaceChildren(...(isOpen(now) ? [] : [first]), ...open.map(one => option(one.id ?? "", one.name)));
    select.value = isOpen(now) ? now ?? "" : NO_CHOICE;
    warning.textContent = now === null || isOpen(now) ? "" : "你選的模型這堂課沒有開放，所以它現在不能回答。請重選一個。";
    warning.hidden = !warning.textContent;
  }
  if (select) draw();

  return Object.assign(part, {
    element: el("div", {class: "part"}, el("h2", {}, "模型"), ...(note ? [el("p", {}, note)] : []),
      ...(select ? [warning, el("div", {class: "model"}, el("div", {class: "fld"}, select))] : [])),
    lock(on){ if (select) select.disabled = on; },
    changed: () => now !== chosen,
    changes: () => ({id: now}),
    start: () => ({id: chosen}),
    take(values){
      if (!isOpen(values.id)) return;
      now = values.id;
      draw();
    },
    split: mine => isOpen(mine.id) ? [mine, null] : [null, mine],
    tell: mine => [`模型：${textOf(mine.id)}`],
    sides(mine, before){
      if (mine) return mine.id === now ? null : twoSides([mine.id, now].map(id => el("mark", {}, textOf(id))));
      return before.id === now ? null : twoSides([now, now].map(textOf));
    },
  });
}
