// The window 要繼續做完嗎, for 繼續 and 再試一次 of a row (docs/design/make-agent.md, section 4.2).
// plan.message: what is left to do. plan.kind: make or update.
WINDOWS.continue = {
  heading: () => working ? `正在做完「${name}」` : `要繼續做完「${name}」嗎？`,
  go: "繼續",
  get working(){ return PLAN && PLAN.kind === "update" ? WINDOWS.edit.working : WINDOWS.create.working; },
  cannot: "現在不能繼續",

  open(){
    const cancel = button("取消", askClose);
    show(this.heading(), [main(PLAN.message)],
         [cancel, button("繼續", () => send({choice: "go_on"}), "main")], {focus: cancel});
  },

  sameAs: plan => plan.window === "continue" && plan.kind === PLAN.kind,

  done: result => (result.kind === "update" ? WINDOWS.edit : WINDOWS.create).done(result),
};
