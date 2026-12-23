// The window with the agents of the Space: 從 Space 選一個 and 換一個 agent (docs/design/make-agent.md, section 7.7).
// plan.project and plan.others: the agents, in the order of step 2. plan.replaces: the name has an agent now.
// The name in the page stays. Other people wrote the names, so el() makes text of them.
const FIND_FROM = 9;   // with this many agents there is a search field, as in step 2

WINDOWS.choose = {
  heading: () => working ? `正在接上「${name}」` : PLAN.replaces ? `「${name}」要換成哪一個？` : `「${name}」要用哪一個 agent？`,
  go: "用這一個",
  working: "正在寫進專案…",
  cannot: "現在不能選 agent",
  failed: () => `「${name}」還沒有接上`,

  open(){
    const all = [...PLAN.project, ...PLAN.others], rows = [];
    const cancel = button("取消", askClose), go = button("用這一個", () => this.press(all[this.chosen()]), "main");
    go.disabled = true;
    const list = (title, agents) => !agents.length ? [] : [el("h2", {}, title), ...agents.map(agent => {
      const number = agent.agent_id === null ? "" : `編號 ${agent.agent_id}`;
      const radio = el("input", {type: "radio", name: "agent", value: all.indexOf(agent)});
      radio.onchange = () => { go.disabled = false; };
      const row = el("label", {class: "tool"}, radio, el("span", {}, el("b", {}, agent.name), ` ${number}`,
        el("small", {}, agent.purpose), ...(agent.can_chat ? [] : [el("small", {}, "還不能聊天，要先準備好。")])));
      rows.push([row, [agent.name, agent.purpose, String(agent.agent_id ?? "")].join("\n").toLowerCase(), radio]);
      return row;
    })];
    const none = el("p", {role: "status", hidden: ""});
    const box = el("div", {class: "choices", role: "radiogroup", "aria-labelledby": "title"},
      ...list("這個專案在用", PLAN.project), ...list("Space 裡其他的", PLAN.others), none);
    const find = el("input", {class: "find", type: "text", placeholder: "找名字、用途或編號", "aria-label": "找 agent", autocomplete: "off"});
    find.oninput = () => {
      const words = find.value.trim().toLowerCase();
      for (const [row, text, radio] of rows){
        row.hidden = !text.includes(words);
        if (row.hidden && radio.checked){ radio.checked = false; go.disabled = true; }   // nobody chooses what is not there
      }
      for (const title of box.querySelectorAll("h2")){
        let row = title.nextElementSibling, some = false;
        for (; row && row.tagName === "LABEL"; row = row.nextElementSibling) some = some || !row.hidden;
        title.hidden = !some;
      }
      none.hidden = rows.some(([row]) => !row.hidden);
      none.textContent = `沒有找到「${find.value.trim()}」。`;
    };
    const long = all.length >= FIND_FROM;
    show(this.heading(), [el("p", {}, `網頁不用改。以後網頁問「${name}」時，由你選的 agent 回答。`),
      ...PLAN.notes.map(note => el("p", {}, note)), ...(long ? [find] : []),
      all.length ? box : el("p", {class: "note"}, "這個 Space 沒有可以選的 agent。")],
      all.length ? [cancel, go] : [cancel], {focus: long ? find : cancel});
  },

  chosen: () => Number(WIN.querySelector("input[name=agent]:checked")?.value ?? -1),

  press(agent){
    if (!agent) return;
    send({choice: "use", ...whichOne(agent)});   // for one that cannot chat yet, 準備好 comes next
  },

  // The backend looks at the chosen agent again.
  sameAs: plan => [...plan.project, ...plan.others].some(agent =>
    pressed.agent_id === undefined ? agent.app_id === pressed.app_id : agent.agent_id === pressed.agent_id),

  done(result){
    const close = button("關閉", () => leave());
    show(`「${name}」接上了${FROM_PAGE ? nowAsk(result) : "，網頁可以找它了。"}`, [...(result.elsewhere ? [el("p", {}, "它是別的地方做的，所以這裡只能換它的工具，其他的不能改。")] : []),
      ...(result.notes || []).map(note => el("p", {}, note))], [close, button("和它聊", () => leave("chat"), "main")],
      {hint: MOCK ? "模擬完成，檔案沒有改。" : "請把 agents.json commit。", focus: close});
  },
};

// 是同一個: plan.before is the name in the 名單, and plan.now is the one on the platform.
WINDOWS.same = {
  heading: () => `「${name}」是同一個 agent 嗎？`,
  go: "是同一個",
  working: "正在寫進專案…",
  cannot: "現在不能確認",
  failed: () => `「${name}」還沒有確認`,

  open(){
    const cancel = button("取消", askClose);
    show(this.heading(), [main(`以前的名字：${PLAN.before}\n現在的名字：${PLAN.now}`)],
         [cancel, button("是同一個", () => send({choice: "same"}), "main")], {focus: cancel});
  },

  sameAs: plan => plan.before === PLAN.before && plan.now === PLAN.now,

  done: () => leave(),   // the list shows it
};
