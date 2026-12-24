// The windows for an agent of this project that does not work (docs/design/make-agent.md, sections 3.1, 7.5 and 7.7).
//   again    重新建立 and 建立新的: the platform does not have it. plan.other: the number has another agent now
//   repair   修好它: nobody can chat with it. plan.app_name: the name of the new App, or null when nothing new is made.
//            plan.again: the old App gets the agent back
//   join     接上: it is not in the 名單
WINDOWS.again = {
  heading: () => working ? `正在建立「${name}」` : `平台上找不到「${name}」`,
  get go(){ return PLAN && PLAN.other ? "建立新的" : "重新建立"; },
  working: "正在建立…",
  cannot: "現在不能重新建立",
  failed: () => `「${name}」還沒有建立`,
  stays: true,
  prepare: WINDOWS.different.prepare,   // F5 in 修改

  open(failure, why){
    const cancel = button("取消", askClose);
    const text = PLAN.other ? "平台上這個編號是另一個 agent。VCStage 不會動它。" : "它可能被刪掉了。";
    show(this.heading(), [
      ...(why ? [el("p", {class: "note", role: "alert"}, why)] : []),
      main(`${text}${this.go}以後，名字和個性都一樣，但是舊的對話不一定看得到。`),
      ...(isTyping() ? [el("p", {}, "你剛剛打的字會放進新的 agent。")] : []),
      ...(failure ? [failedBox(failure)] : [])],
      [cancel, button(this.go, () => send({choice: "again", ...typedWords()}), "main")], {focus: cancel});
  },

  sameAs: plan => plan.window === "again" && plan.other === PLAN.other && sameFields(plan.fields, PLAN.fields),
  done: result => madeInPlace(`「${name}」建好了${nowAsk(result)}`, result),
};

WINDOWS.repair = {
  heading: () => working ? `正在修好「${name}」` : `要讓「${name}」可以聊天嗎？`,
  go: "修好它",
  working: "正在準備…",
  cannot: "現在不能修好它",
  failed: () => `「${name}」還沒有修好`,

  open(failure, why){
    const cancel = button("取消", askClose);
    const texts = PLAN.app_name ? [
      main("它還在 Agent Builder，但是現在不能聊天。VCStage 可以幫它準備好。它的個性和設定都不會變。"),
      el("p", {}, `Agent Builder 會多一個項目，名字是 ${PLAN.app_name}。同一組的人也能用。以前的對話看不到了。`)]
      : [main(PLAN.again ? "它還在 Agent Builder。VCStage 會把聊天接回去。它的個性和設定都不會變。"
        : "它在 Agent Builder 已經有另一個可以聊天的項目，可能是組員準備的。VCStage 會改用那一個。以前的對話看不到了。")];
    show(this.heading(), [...(why ? [el("p", {class: "note", role: "alert"}, why)] : []), ...texts],
         [cancel, button("修好它", () => send({choice: "repair"}), "main")], {focus: cancel});
  },

  sameAs: plan => plan.window === "repair" && plan.app_name === PLAN.app_name && plan.again === PLAN.again,

  done(result){
    const close = button("關閉", () => leave());
    show(`「${name}」修好了${nowAsk(result)}`, (result.notes || []).map(note => el("p", {}, note)),
         [close, button("和它聊", () => leave("chat"), "main")],
         {hint: MOCK ? "模擬完成，沒有真的準備。" : "請把 agents/ 和 agents.json 一起 commit。", focus: close});
  },
};

WINDOWS.join = {
  heading: () => working ? `正在接上「${name}」` : `要接上「${name}」嗎？`,
  go: "接上",
  working: "正在寫進專案…",
  cannot: "現在不能接上",
  failed: () => `「${name}」還沒有接上`,

  open(){
    const cancel = button("取消", askClose);
    show(this.heading(), [main("平台上有它，但是網頁還找不到它。接上以後，你的網頁就能找它。平台上的它不會變。")],
         [cancel, button("接上", () => send({choice: "join"}), "main")], {focus: cancel});
  },

  sameAs: plan => plan.window === "join" && plan.name === PLAN.name,

  done(result){
    const close = button("關閉", () => leave());
    show(`「${name}」接上了${FROM_PAGE ? nowAsk(result) : "，網頁可以找它了。"}`, [], [close, button("和它聊", () => leave("chat"), "main")],
         {hint: MOCK ? "模擬完成，檔案沒有改。" : "請把 agents.json commit。", focus: close});
  },
};
