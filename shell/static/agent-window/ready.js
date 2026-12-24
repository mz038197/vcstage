// The window 準備好: an agent of the Space cannot chat yet, and the student decides if VCStage makes its App
// (docs/design/make-agent.md, sections 7.7 and 11.6). plan.app_name: the name of the new App on the platform.
// plan.for_chat: the student came from 和它聊. plan.is_ready: somebody prepared it, so nothing new is made.
WINDOWS.ready = {
  heading: () => working ? `正在準備「${name}」` : PLAN.is_ready ? `「${name}」已經可以聊天了` : `要讓「${name}」可以聊天嗎？`,
  get go(){ return PLAN && PLAN.is_ready ? "用它" : "準備好"; },
  working: "正在準備…",
  cannot: "現在不能準備這個 agent",
  failed: () => `「${name}」還沒有準備好`,

  open(){
    const cancel = button("取消", askClose);
    const parts = PLAN.is_ready ? [main("它在 Agent Builder 已經準備好了，不用再做一次。")]
      : [main("它在 Agent Builder 做好了，但是還不能在這裡聊天。VCStage 可以幫它準備好。它的個性和設定都不會變。"),
         el("p", {}, `Agent Builder 會多一個項目，名字是 ${PLAN.app_name}。同一組的人也能用。`)];
    show(this.heading(), parts, [cancel, button(this.go, () => send({choice: "ready"}), "main")], {focus: cancel});
  },

  sameAs: plan => plan.agent_id === PLAN.agent_id && plan.app_name === PLAN.app_name && plan.is_ready === PLAN.is_ready,

  done(result){
    const notes = result.notes || [], forChat = PLAN ? PLAN.for_chat : result.in_space;
    if (forChat && !notes.length) return leave("chat");
    const close = button("關閉", () => leave());
    show(`「${name}」準備好了${nowAsk(result)}`, notes.map(note => el("p", {}, note)),
         [close, button("和它聊", () => leave("chat"), "main")],
         {hint: MOCK ? "模擬完成，沒有真的準備。" : result.in_space ? "" : "請把 agents.json commit。", focus: close});
  },
};
