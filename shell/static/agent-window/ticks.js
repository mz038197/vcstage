// The tools of an agent, one group for each MCP server of the Space (shell/agent_ticks.py). The student ticks single tools.
// titles of a group: the Chinese name of a tool. The student reads it, and the changes have the name of the platform.
// A setting of agent.js. The ticks of a group are a list of names, or null: the platform does not say which tools it has.
const UNCLEAR = "平台沒有寫是哪些。";
const sameNames = (one, other) => one === null || other === null ? one === other
  : one.length === other.length && one.every(name => other.includes(name));

function makeTicks({groups, note, details: why}){
  const begin = {}, now = {}, boxes = [], folds = {}, lists = {};
  const titleOf = (one, name) => one.titles[name] || name;
  const part = {canChange: groups !== null, onChange: null, onAuthorize: null};
  for (const one of groups || []) begin[one.mcp_id] = now[one.mcp_id] = one.ticked;

  function count(id){
    folds[id].count(now[id] === null ? "平台沒有寫勾了哪些" : tickedCount(now[id].length));
  }

  function tick(id, name, on){
    const names = (now[id] || []).filter(one => one !== name);
    if (on) names.push(name);
    now[id] = !names.length && begin[id] === null ? null : names;   // no tick again: the group stays as it is
    count(id);
    if (part.onChange) part.onChange();
  }

  // The tools that are ticked, and that nobody can read now.
  function lostOf(one){
    const id = one.mcp_id, can = one.tools.map(tool => tool.name);
    return [...new Set([...(begin[id] || []), ...(now[id] || [])])].filter(name => !can.includes(name));
  }

  // The ticked tools come first, as they were when the window opened. So no tool moves while the student ticks.
  function drawTools(one){
    const id = one.mcp_id, first = begin[id] || [];
    const lost = lostOf(one).map(name => ({name, about: "現在讀不到", lost: true}));
    const isFirst = tool => first.includes(tool.name);
    const all = [...lost, ...one.tools.filter(isFirst), ...one.tools.filter(tool => !isFirst(tool))];
    lists[id].replaceChildren(...all.map(tool => {
      const box = el("input", {type: "checkbox", onchange: () => tick(id, tool.name, box.checked)});
      box.checked = (now[id] || []).includes(tool.name);
      boxes.push(box);
      return el("label", {class: "tool"}, box, el("span", {}, titleOf(one, tool.name), ...(tool.about ? [el("small", {class: tool.lost ? "lost" : ""}, tool.about)] : [])));
    }));
  }

  // 去第 3 步. It stays when the window draws itself again, so lock() also holds it.
  function toStep3(id){
    const go = button("去第 3 步", () => part.onAuthorize && part.onAuthorize(id), "ghost small");
    boxes.push(go);
    return go;
  }

  function drawGroup(one){
    const id = one.mcp_id;
    lists[id] = el("div", {class: "ticks"});
    drawTools(one);
    folds[id] = makeFold(id, one.name, one.help || lostOf(one).length > 0,
      ...(one.careful ? [el("p", {class: "small"}, "日曆、寄信和 Discord 的工具，不會先問你。")] : []),
      ...(one.ticked === null ? [el("p", {}, el("b", {}, UNCLEAR), "你不勾，就不會動它。你勾了，就只用你勾的。")] : []),
      ...(one.note ? [one.authorize ? el("div", {class: "row"}, el("p", {}, one.note), toStep3(id)) : el("p", {}, one.note)] : []),
      ...details(one.details), lists[id]);
    boxes.push(folds[id].button);
    count(id);
    return folds[id].element;
  }

  const nothing = groups && !groups.length && !note ? "這個 Space 還沒有 MCP 工具。" : note;
  const element = el("div", {class: "part"}, el("h2", {}, "工具"), ...(nothing ? [el("p", {}, nothing)] : []), ...details(why),
    ...(groups || []).map(drawGroup));
  const isChanged = id => !sameNames(now[id], begin[id]);

  // What two versions of one group say, for the names that are not in both. isMine: the student changed this group.
  // Else other is the version of before, and both sides say what the platform has now.
  function sidesOf(one, other, isMine){
    const theirs = now[one.mcp_id];
    if (sameNames(other, theirs)) return null;
    const only = [...new Set([...(other || []), ...(theirs || [])])].filter(name => !(other && theirs) || other.includes(name) !== theirs.includes(name));
    const both = other && theirs ? other.filter(name => theirs.includes(name)).length : 0;
    return [isMine ? other : theirs, theirs].map(names => el("p", {}, `${one.name}：`, ...(names === null ? ["\n", UNCLEAR]
      : [...only.flatMap(name => [`\n${names.includes(name) ? "有" : "沒有"} `, isMine ? el("mark", {}, titleOf(one, name)) : titleOf(one, name)]), both ? `\n其他 ${both} 個一樣` : ""])));
  }

  if (!groups) return Object.assign(part, {element});
  return Object.assign(part, {
    element,
    lock(on){ for (const box of boxes) box.disabled = on; },
    changed: () => Object.keys(now).some(isChanged),
    changes: () => Object.fromEntries(Object.keys(now).filter(isChanged).map(id => [id, now[id]])),
    start: () => ({...begin}),
    // The ticks of an older plan, or from before F5. "Nobody knows" is not a choice, so it changes nothing.
    take(values){
      for (const one of groups){
        const id = one.mcp_id, names = values[id];
        if (!names || !names.length && begin[id] === null) continue;
        now[id] = [...names];
        count(id);
        drawTools(one);
      }
    },
    split(mine){
      // Without its group nobody can tick a tool. When the platform does not say the tools, "no tick" is not a choice (take).
      const isGone = ([id, names]) => names.length ? !(id in begin) : begin[id] === null;
      const part = fits => { const found = Object.entries(mine).filter(fits); return found.length ? Object.fromEntries(found) : null; };
      return [part(one => !isGone(one)), part(isGone)];
    },
    tell: mine => groups.filter(one => mine[one.mcp_id]).map(one => {
      const names = mine[one.mcp_id], first = begin[one.mcp_id] || [];
      const said = [["勾", names.filter(name => !first.includes(name))], ["不勾", first.filter(name => !names.includes(name))]];
      return `${one.name}：${said.filter(([, some]) => some.length).map(([word, some]) => `${word} ${some.map(name => titleOf(one, name)).join("、")}`).join("，")}`;
    }),
    sides(mine = {}, before = null){
      const found = groups.map(one => {
        const id = one.mcp_id;
        if (mine[id] !== undefined) return sidesOf(one, mine[id], true);
        return before && sidesOf(one, before[id] === undefined ? [] : before[id], false);
      }).filter(Boolean);
      return found.length ? [found.map(one => one[0]), found.map(one => one[1])] : null;
    },
  });
}
