// The fields of the 確認視窗: Space, 名字, 用途, 個性, 工具. The backend checks them (shell/agent_window.py).

// start: the fields of the Agent 設定, or {} for a new agent. typed: {fields, space_id}, the words before F5.
// myTool: the name of one tool of this project for the text, or null.
// spaces is empty when the project already has a Space. withTools: false for 修改, because the platform holds the tools.
const MY_TOOLS = "我的工具", ALL_TOOLS = "vans-mcp 全部";
const TEXTS = ["name", "purpose", "personality"];
// 修改 has no tools: then only the texts count.
const sameFields = (one, other) =>
  [...TEXTS, ...("tools" in one && "tools" in other ? ["tools"] : [])].every(key => (one[key] || "").trim() === (other[key] || "").trim());

// The plan is of a PEAS agent (shell/peas_agents.py): no Space, no first tools, and a saved file counts at once.
const inPeas = plan => !!plan && plan.source === "peas";
const commitText = plan => inPeas(plan) ? "請把 agents/ commit。" : "請把 agents/ 和 agents.json 一起 commit。";

// The choice of a Space.
function spaceSelect(spaces, chosen){
  const box = el("select", {}, el("option", {value: ""}, "請選一個"),
    ...spaces.map(space => el("option", {value: space.id}, `${space.name}（${space.id}）`)));
  box.value = chosen ?? "";
  return box;
}

// The two 工具, and what to be careful about. onChoose gets the new one.
function toolsField({chosen, myTool, onChoose}){
  const careful = el("p", {class: "careful"}, "小心：日曆、寄信和傳 Discord 訊息，VansPod 都不會跳出來問你。你確定需要，再選這個。");
  careful.hidden = chosen !== ALL_TOOLS;

  function tool(value, about){
    const box = el("input", {type: "radio", name: "tools", value});
    box.checked = chosen === value;
    box.onchange = () => {
      careful.hidden = value !== ALL_TOOLS;
      onChoose(value);
    };
    return el("label", {class: "tool"}, box, el("span", {}, value, el("small", {}, about)));
  }

  return el("fieldset", {}, el("legend", {}, "工具"),
    tool(MY_TOOLS, `只用你自己做的工具${myTool ? `，例如「${myTool}」` : ""}。`),
    tool(ALL_TOOLS, "還有日曆、寄信、找資料、改檔案等等。"),
    el("div", {"aria-live": "polite"}, careful));
}

function makeForm({spaces = [], start = {}, typed = {}, myTool = null, withTools = true, onType}){
  const boxes = {}, notes = {}, begin = {...(withTools ? {tools: MY_TOOLS} : {}), ...start}, words = {...begin, ...typed.fields};

  function field(key, label, box){
    box.id = key;
    box.setAttribute("aria-describedby", `${key}-wrong`);
    box.oninput = () => { problem(key, ""); onType(); };
    boxes[key] = box;
    notes[key] = el("p", {class: "wrong", id: `${key}-wrong`, "aria-live": "polite"});
    return [el("label", {class: "fld"}, label, box), notes[key]];
  }

  function problem(key, text){
    notes[key].textContent = text;
    if (boxes[key]) boxes[key].setAttribute("aria-invalid", String(!!text));
  }

  function spaceField(){
    if (!spaces.length) return [];
    if (spaces.length === 1) return [el("p", {}, `Space：${spaces[0].name}（${spaces[0].id}）`)];
    return field("space", "Space", spaceSelect(spaces, typed.space_id));
  }

  const name = el("input", {type: "text", placeholder: "例：海盜店長", autocomplete: "off"});
  const purpose = el("textarea", {rows: 1, placeholder: "例：用海盜的口氣和客人聊天"});
  const personality = el("textarea", {rows: 4,
    placeholder: "例：你是一位海盜，開了一間小點心店。說話要像海盜，但是要有禮貌。"});
  purpose.onkeydown = event => { if (event.key === "Enter" && !event.isComposing) event.preventDefault(); };   // one line
  if (withTools) notes.tools = el("p", {class: "wrong", "aria-live": "polite"});
  const aboutName = el("div", {class: "about-name", "aria-live": "polite", hidden: ""});
  let aboutNow = "";
  const element = el("div", {class: "form"}, ...spaceField(), ...field("name", "名字", name), aboutName,
    ...field("purpose", "用途", purpose), ...field("personality", "個性", personality),
    ...(withTools ? [toolsField({chosen: words.tools, myTool, onChoose: value => {
      words.tools = value;
      problem("tools", "");
      onType();
    }}), notes.tools] : []));
  for (const key of TEXTS) boxes[key].value = words[key] || "";
  name.addEventListener("input", () => problem("name", name.value.trim() ? "" : "還沒有寫名字。"));
  const fields = () => ({name: name.value, purpose: purpose.value.replace(/\s*\n\s*/g, " "),   // a paste can have more lines
                         personality: personality.value, ...(withTools ? {tools: words.tools} : {})});

  return {
    element,
    fields,
    first: name,
    hasName: () => !!name.value.trim(),
    changed: () => !sameFields(fields(), begin),
    // What the student reads under the name: texts, and then buttons. The same texts keep the focus in a button.
    aboutName(texts, buttons = []){
      const next = JSON.stringify([texts, buttons.map(one => one.textContent)]);
      if (next === aboutNow) return;
      aboutNow = next;
      aboutName.hidden = !texts.length;
      aboutName.replaceChildren(...texts.map(text => el("p", {}, text)), ...(buttons.length ? [el("div", {class: "row"}, ...buttons)] : []));
    },
    space: () => spaces.length === 1 ? spaces[0].id : boxes.space && boxes.space.value ? Number(boxes.space.value) : null,
    lock(on){ for (const box of element.querySelectorAll("input, textarea, select, button")) box.disabled = on; },
    // Show the text under each wrong field, and give the first of them.
    show(problems){
      for (const key of Object.keys(notes)) problem(key, problems[key] || "");
      return ["space", ...TEXTS].filter(key => problems[key]).map(key => boxes[key])[0];
    },
  };
}
