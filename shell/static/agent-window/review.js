// The window 看內容並建立 and 看差別並更新 (docs/design/make-agent.md, section 7.1). plan.kind: make or update.
// plan.fields: the file. plan.before: what was sent last, or null. Only the 工具 and the Space can be chosen here.
// Without tools in plan.fields, the first tools are connected already, and nothing here changes them.
const isMake = () => !!PLAN && PLAN.kind === "make";   // no plan: F5, and VCStage cannot give one now

WINDOWS.review = {
  heading: () => isMake() ? `把「${name}」建立到 Agent Builder？` : `把${called()}更新到 Agent Builder？`,
  go: "送出",
  get working(){ return isMake() ? WINDOWS.create.working : WINDOWS.edit.working; },
  cannot: "現在不能送出",
  wide: true,

  prepare(plan, before){
    if (plan.spaces && plan.space_id === null && !plan.spaces.length) return "你的帳號還沒有可以用的 Space。請問老師。";
    // The choice stays after a failure and after F5, but only for the same file.
    const kept = before.from && sameFields(before.from, plan.fields) ? before : {};
    this.tools = (kept.fields || {}).tools || plan.fields.tools;
    this.space = plan.spaces && plan.spaces.length === 1 ? plan.spaces[0].id : kept.space_id ?? null;
  },

  open(failure, why){
    const {fields, before, kind, spaces} = PLAN;
    const hasTools = "tools" in fields;
    const go = button("送出", () => send({choice: "send", ...(hasTools ? {fields: {tools: this.tools}} : {}), space_id: this.space}), "main");
    const check = () => { go.disabled = !!(spaces && spaces.length > 1 && this.space === null); };
    const rows = ["name", "purpose", "personality"].map(key =>
      el("div", {}, el("dt", {}, FIELD_TITLES[key]), reviewed(key, fields[key], before && before[key])));
    const wasTools = hasTools && before && before.tools !== fields.tools ? [el("p", {}, `工具原來是：${before.tools}`)] : [];
    const same = kind === "make" || before && before.name !== fields.name ? sameInSpace(PLAN, fields.name) : [];
    const about = [renameText(PLAN, fields.name),
                   same.length ? sameText(same) + (kind === "make" ? "送出會再做一個。" : "") : ""].filter(Boolean);
    show(this.heading(), [
      ...why ? [el("p", {class: "note", role: "alert"}, why)] : [],
      kind === "make" ? el("p", {}, "請先看一次。建立後，右邊和你的網頁就能找它。")
        : el("p", {}, "檔案改過了。", el("mark", {}, "有底色的"), "是這次改的，其他都一樣。"),
      ...about.map(text => el("p", {class: "note"}, text)),
      ...this.spaceParts(spaces || [], check), el("dl", {class: "review"}, ...rows),
      ...(hasTools ? [el("div", {class: "form"},
        toolsField({chosen: this.tools, myTool: PLAN.my_tool, onChoose: value => { this.tools = value; }}))] : []),
      ...wasTools, ...(failure ? [failedBox(failure)] : [])],
      [button("取消", askClose), go], {hint: "想改內容時，請按「取消」，再請 Coding Agent 改檔案。"});
    check();
    (go.disabled ? document.getElementById("space") : go).focus();
  },

  spaceParts(spaces, check){
    if (spaces.length < 2) return spaces.map(space => el("p", {}, `Space：${space.name}（${space.id}）`));
    const box = spaceSelect(spaces, this.space);
    box.id = "space";
    box.onchange = () => { this.space = box.value ? Number(box.value) : null; check(); };
    return [el("div", {class: "form"}, el("label", {class: "fld"}, "Space", box))];
  },

  sameAs: plan => plan.window === "review" && plan.kind === PLAN.kind && sameFields(plan.fields, PLAN.fields)
    && (plan.before === null ? PLAN.before === null : PLAN.before !== null && sameFields(plan.before, PLAN.before)),

  done(result){
    if (result.kind === "make") return WINDOWS.create.done(result);
    doneBox(`「${name}」更新好了`, "如果它還是照舊的說，請按「新對話」。", result);
  },
};

// The file and the platform say the same already, so there is nothing to ask. Only the 建立記錄 can be old.
WINDOWS.equal = {
  heading: () => `正在看「${name}」`,
  go: "繼續",
  working: "正在看…",
  cannot: "現在不能送出",
  open: () => send({choice: "go_on"}),
  sameAs: plan => plan.window === "equal",
  done: result => doneBox(`「${name}」已經是最新`, "專案和平台的內容一樣，沒有送出東西。", result, ""),
};

function doneBox(title, text, result, hint = "請把 agents/ 和 agents.json 一起 commit。", more = []){
  const close = button("關閉", () => leave()), {parts, buttons} = renameParts(result);
  show(title, [main(text), ...(result.notes || []).map(note => el("p", {}, note)), ...details(result.details), ...parts],
       [close, ...more, ...buttons], {hint: MOCK ? "模擬完成，沒有真的更新。" : hint, focus: buttons[0] || close});
}
