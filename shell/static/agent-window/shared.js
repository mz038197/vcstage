// The first change of an agent that somebody else made (docs/design/make-agent.md, section 7.3). The student chooses
// 和組員用同一個 or 建立自己的. After the first one the window of the button opens.
const COMMIT = "請把 agents/ 和 agents.json 一起 commit。組員 pull 以後，也會改用這一個。";

// The words that the student typed in 修改 before this window came. The new agent gets them.
const typedWords = () => isTyping() ? {fields: form.fields()} : {};

// done() of a new agent that takes the place of the old one in the project.
function madeInPlace(title, result){
  const close = button("關閉", () => leave());
  const goOn = DO === "edit" ? button("繼續修改", editAgain) : null, {parts, buttons} = renameParts(result);
  show(title, [...(result.notes || []).map(note => el("p", {}, note)), ...details(result.details), ...parts],
       [close, ...(goOn ? [goOn] : []), button("和它聊", () => leave("chat"), buttons.length ? "ghost" : "main"), ...buttons],
       {hint: MOCK ? "模擬完成，沒有真的建立。" : COMMIT, focus: buttons[0] || close});
}

WINDOWS.shared = {
  heading: () => working ? `正在處理「${name}」` : `「${name}」已經有人建好了`,
  go: "請等一下",
  get working(){ return pressed && pressed.choice === "own" ? "正在建立…" : "正在記住你選的…"; },
  cannot: "現在不能改這個 agent",
  failed: () => pressed && pressed.choice === "share" ? `「${name}」還沒有改` : `「${name}」還沒有建立`,
  stays: true,
  prepare: WINDOWS.different.prepare,   // F5 in 修改

  open(failure, why){
    const cancel = button("取消", askClose);
    const card = (title, lines, body) => el("button", {class: "choice", type: "button", onclick: () => send(body())},
      el("b", {}, title), ...lines.map(line => el("span", {}, line)));
    if (PLAN.to_delete) return show(this.heading(), [
      ...(why ? [el("p", {class: "note", role: "alert"}, why)] : []), main("它可能是組員做的。你確定可以改它嗎？"),
      ...(failure ? [failedBox(failure)] : [])],
      [cancel, button("我們一起用的，可以", () => send({choice: "share"}), "main")], {focus: cancel});
    show(this.heading(), [
      ...(why ? [el("p", {class: "note", role: "alert"}, why)] : []),
      el("p", {}, "這台電腦第一次改它。你想怎麼做？"),
      card("和組員用同一個", ["你改了，組員的也會跟著變。", "你自己在別台電腦建的，也選這個。"], () => ({choice: "share"})),
      card("建立自己的", ["會多一個新的，原來那個不會變。", "這是老師發的範例，或別組的專案時，選這個。"],
           () => ({choice: "own", ...typedWords()})),
      el("p", {}, "選好以後，這台電腦會記住，下次不再問。"),
      ...(failure ? [failedBox(failure)] : [])], [cancel], {focus: cancel});
  },

  sameAs: plan => plan.window === "shared" && plan.name === PLAN.name && !plan.to_delete === !PLAN.to_delete,

  done(result){
    if (result.shared) return openNext();   // the plan of the same button again
    madeInPlace(`已經建立你自己的「${name}」。`, result);
  },
};
