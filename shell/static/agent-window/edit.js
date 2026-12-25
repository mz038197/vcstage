// The window 修改 (docs/design/make-agent.md, section 7.6). plan.fields: the file. plan.unsent: it has changes that
// the platform does not have yet. The window has no tools: the line of the file stays.
WINDOWS.edit = {
  heading: () => `修改${called()}`,
  go: "儲存",
  get working(){ return inPeas(PLAN) ? "儲存中…" : "正在更新到 Agent Builder…"; },
  cannot: "現在不能修改",

  prepare(plan, before){
    if (form) return;
    // F5 after the file changed: the words of the student come from an older file, so the press must not take the new one.
    const typed = before.fields;
    if (typed && before.from && !sameFields(before.from, plan.fields) && !sameFields(typed, plan.fields))
      PLAN = {...plan, plan_id: "", fields: before.from};
    form = makeForm({start: PLAN.fields, typed: before, withTools: false, onType: () => form.onType()});
  },

  open(failure){
    const wrong = form.show((failure && failure.fields) || {});
    const go = button(failure && failure.retry ? "再試一次" : "儲存", () => send({choice: "save", fields: form.fields()}), "main");
    const hint = () => {
      const wanted = form.fields().name.trim(), same = wanted === PLAN.name ? [] : sameInSpace(PLAN, wanted);
      form.aboutName([renameText(PLAN, wanted), same.length ? sameText(same) : ""].filter(Boolean));
      go.disabled = !form.hasName() || !(PLAN.unsent || form.changed());
      return !form.hasName() ? "先寫名字，才能儲存。" : inPeas(PLAN) ? "儲存後，下一則訊息就用新的內容。" : "按儲存就會更新到 Agent Builder。";
    };
    form.onType = () => { document.getElementById("hint").textContent = hint(); };
    const unsent = PLAN.unsent ? [el("p", {class: "note"}, "檔案裡有還沒更新的修改。按儲存會一起更新。")] : [];
    const notes = (PLAN.notes || []).map(note => el("p", {class: "note"}, note));
    show(this.heading(), [...unsent, ...notes, form.element, ...(failure ? [failedBox(failure)] : [])], [button("取消", askClose), go],
         {hint: hint(), focus: wrong || (failure && !go.disabled ? go : form.first)});
  },

  // The file is as the student saw it, or as the student typed it, and nobody changed the platform.
  sameAs: plan => plan.window === "edit" && (sameFields(plan.fields, PLAN.fields) || sameFields(plan.fields, form.fields())),

  done(result){
    const close = button("關閉", () => leave()), {parts, buttons} = renameParts(result);
    show(`「${name}」存好了`, [main(`${inPeas(PLAN) ? "下一則訊息就用新的內容。" : "Agent Builder 也更新好了。"}如果它還是照舊的說，請按「新對話」。`),
                               ...(result.notes || []).map(note => el("p", {}, note)), ...details(result.details), ...parts],
         [close, ...buttons], {hint: MOCK ? "模擬完成，沒有真的更新。" : commitText(PLAN), focus: buttons[0] || close});
  },
};
