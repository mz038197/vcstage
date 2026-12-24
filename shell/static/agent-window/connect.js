// The window 接上工具, for an agent whose tools wait (docs/design/make-agent.md, section 6.4).
WINDOWS.connect = {
  heading: () => working ? `正在接上「${name}」的工具` : `要接上「${name}」的工具嗎？`,
  go: "接上工具",
  working: "正在接上工具…",
  cannot: "現在不能接上工具",

  open(){
    const cancel = button("取消", askClose);
    show(this.heading(), [main(PLAN.message)],
         [cancel, button("接上工具", () => send({choice: "go_on"}), "main")], {focus: cancel});
  },

  sameAs: plan => plan.window === "connect",

  // result.tools_waiting: the tools are still not there. The notes say why.
  done(result){
    const close = button("關閉", () => leave());
    show(result.tools_waiting ? `「${name}」還沒接上工具` : `「${name}」接上工具了`,
         [...(result.notes || []).map(note => el("p", {}, note)), ...details(result.details)],
         [close], {hint: MOCK ? "模擬完成，沒有真的接上。" : "", focus: close});
  },
};
