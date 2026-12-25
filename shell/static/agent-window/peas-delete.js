// The window 刪除 for a PEAS agent (shell/peas_agents.py). It is the one of delete.js with other words: there is no
// platform, and the Agent 設定 goes away too.
WINDOWS.peas_delete = {
  ...WINDOWS.delete,
  heading: () => working ? `正在刪除「${name}」` : `要刪掉「${name}」嗎？`,
  go: "刪掉它",

  onPlatform: () => [],

  lines(){
    const {pages, unclear, unnamed} = PLAN, shown = pages.slice(0, MOST_PAGES).join("、");
    const rest = pages.length > MOST_PAGES ? `，還有 ${pages.length - MOST_PAGES} 頁` : "";
    return [
      ["會刪掉它的 Agent 設定，還有這台電腦上和它的對話。", el("b", {}, "對話刪掉就救不回來"), "。"],
      [(pages.length ? `有 ${pages.length} 頁還在用它：${shown}${rest}。刪掉以後，那些網頁會問不到它。` : "在這個專案裡，沒有找到用它的網頁。")
        + (unclear.length ? `另外有 ${unclear.length} 頁看不出來：${unclear.join("、")}。` : "")],
      ...(unnamed ? [[`有 ${unnamed} 頁沒有寫要問誰，現在問的是它。`]] : []),
      ...(PLAN.is_partner ? [["右邊現在和它聊。刪掉以後，請換一個人聊。"]] : []),
    ];
  },

  done(result){
    const close = button("關閉", () => leave());
    show(`「${name}」已經刪掉了。`, (result.notes || []).map(note => el("p", {}, note)), [close],
         {hint: MOCK ? "模擬完成，專案的檔案沒有變。" : "請把 agents/ commit。", focus: close});
  },
};
