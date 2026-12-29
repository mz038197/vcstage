// The windows for 刪除 and 繼續刪除, and for 接回去 (docs/design/make-agent.md, section 9). Only the student can press.
// plan.elsewhere: this project did not make the agent, so it has no file here, and its address has its number.
// plan.gone: the platform does not have the agent any more. plan.goes_on: an earlier 刪除 stopped in the middle.
const READ_FIRST = 1000;   // milliseconds before the red button works, so a double click cannot press it
const MOST_PAGES = 5;

WINDOWS.delete = {
  heading: () => working ? `正在刪除「${name}」`
    : PLAN.gone && !PLAN.goes_on ? `要把${called()}從專案拿掉嗎？` : PLAN.goes_on ? `要繼續刪除${called()}嗎？` : `要刪掉${called()}嗎？`,
  get go(){ return !PLAN ? "刪掉它" : PLAN.goes_on ? "繼續刪除" : PLAN.gone ? "拿掉" : "刪掉它"; },
  working: "正在刪除…",
  cannot: "現在不能刪除",
  failed: () => `「${name}」還沒有刪好`,
  stays: true,

  // There is no sameAs(): after a plan that was too old the student looks again before the press.
  open(failure, why){
    if (failure) return this.stopped(failure);
    const cancel = button("取消", askClose);
    const go = button(this.go, () => send({choice: "delete"}), "danger");
    go.disabled = true;
    setTimeout(() => { go.disabled = working; }, READ_FIRST);
    show(this.heading(), [
      ...(why ? [el("p", {class: "note", role: "alert"}, why)] : []),
      ...this.onPlatform(),
      el("ul", {}, ...this.lines().map(line => el("li", {}, ...[line].flat())))],
      [cancel, go], {focus: cancel, top: !BY_AGENT ? [] :
        [el("p", {class: "note-top"}, el("b", {}, "Coding Agent 想刪掉這個 agent。"), el("br", {}), "它不能自己刪。要不要刪，由你決定。")]});
  },

  onPlatform: () => [
    el("dl", {class: "review"},
      el("div", {}, el("dt", {}, "平台名字"), el("dd", {}, `${PLAN.platform_name}（編號 ${PLAN.agent_id}）`)),
      el("div", {}, el("dt", {}, "Space"), el("dd", {}, PLAN.space.name ? `${PLAN.space.name}（${PLAN.space.id}）` : `編號 ${PLAN.space.id}`))),
    ...(PLAN.gone ? [main("平台上已經沒有它了。")] : [])],

  lines(){
    const {pages, unclear, unnamed} = PLAN, shown = pages.slice(0, MOST_PAGES).join("、");
    const rest = pages.length > MOST_PAGES ? `，還有 ${pages.length - MOST_PAGES} 頁` : "";
    return [
      ...(PLAN.gone ? [] : [[el("b", {}, "刪掉就救不回來"), "，和它的對話也可能不見。"], ["同一組的人也", el("b", {}, "不能再用它"), "。"]]),
      ...(PLAN.elsewhere ? [["它", el("b", {}, "不是這個專案做的"), "，別人可能在用。"]] : []),
      ...(!PLAN.gone || PLAN.goes_on ? ["你在對話裡傳的圖片也會一起刪掉。"] : []),
      (pages.length ? `有 ${pages.length} 頁還在用它：${shown}${rest}。${PLAN.gone ? "" : "刪掉以後，那些網頁會問不到它。"}` : "在這個專案裡，沒有找到用它的網頁。")
        + (unclear.length ? `另外有 ${unclear.length} 頁看不出來：${unclear.join("、")}。` : ""),
      ...(unnamed ? [`有 ${unnamed} 頁沒有寫要問誰，現在問的是它。${PLAN.gone ? "拿掉" : "刪掉"}以後，${unnamed > 1 ? "那些頁" : "那一頁"}也會問不到。`] : []),
      ...(PLAN.is_partner ? [`右邊現在和它聊。${PLAN.gone ? "拿掉" : "刪掉"}以後，請換一個人聊。`] : []),
      "別的專案可能也在用，這裡看不到。",
      ...(PLAN.elsewhere ? [] : ["專案裡的 Agent 設定會留著，以後可以再建一個新的。"]),
    ];
  },

  // A failure that does not help to press again. After half_deleted the student has both ways.
  stopped(failure){
    const close = button("關閉", askClose);
    const ways = failure.code !== "half_deleted" ? [] : [
      button("接回去", () => this.otherWay("send")), button("繼續刪除", () => this.otherWay("delete"), "danger")];
    show(this.failed(), [failedBox(failure)], [close, ...ways], {focus: close});
  },

  otherWay: what => openOther(file || FILE ? {do: what, file: file || FILE}
    : {do: "delete", agent_id: ASKED.agent_id, ...(what === "send" ? {want: "put_back"} : {})}),

  done(result){
    const close = button("關閉", () => leave());
    show(PLAN && PLAN.gone && !PLAN.goes_on ? `「${name}」已經從專案拿掉了。` : `平台上的「${name}」已經刪掉了。`,
         (result.notes || []).map(note => el("p", {}, note)), [close],
         {hint: MOCK ? "模擬完成，沒有真的刪除。" : result.file ? "請把 agents/ 和 agents.json 一起 commit。"
           : result.listed ? "請把 agents.json commit。" : "", focus: close});
  },
};

WINDOWS.put_back = {
  heading: () => working ? `正在接回「${name}」` : `要把「${name}」接回去嗎？`,
  go: "接回去",
  working: "正在接回去…",
  cannot: "現在不能接回去",
  failed: () => `「${name}」還沒有接回去`,

  open(){
    const cancel = button("取消", askClose);
    show(this.heading(), [main("上次沒有刪完，所以它現在不能聊天。接回去以後就可以聊天，也不會刪掉它。")],
         [cancel, button("接回去", () => send({choice: "put_back"}), "main")], {focus: cancel});
  },

  sameAs: plan => plan.window === "put_back",

  done(result){
    const close = button("關閉", () => leave());
    show(`「${name}」接回去了，沒有刪掉。`, [], [close, button("和它聊", () => leave("chat"), "main")],
         {hint: MOCK ? "模擬完成，沒有真的接上。" : "", focus: close});
  },
};
