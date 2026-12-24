// The two windows in which the student chooses between two versions. Nothing changed yet when they open.
//   different   the project and the platform (docs/design/make-agent.md, section 7.2)
//   typed       the words of the student and the file, which the Coding Agent just changed (section 7.6)
// While the student types in 修改, 取消 goes back to the form, and all the words are still there.
const isTyping = () => !!form && !saved;

WINDOWS.different = {
  heading: () => `${called()}有兩種內容，要用哪一種？`,
  go: "用專案的",
  working: "正在換成你選的內容…",
  cannot: "現在不能看差別",
  wide: true,
  stays: true,

  // F5 in 修改: the words that the student sent before are still there.
  prepare(plan, before){
    if (form || DO !== "edit" || saved || !before.fields) return;
    WINDOWS.edit.prepare(plan, before);
    EDITED = asEdit(PLAN);
  },

  open(failure, why){
    const cancel = button("取消", askClose), typing = isTyping();
    show(this.heading(), [
      ...(why ? [el("p", {class: "note", role: "alert"}, why)] : []),
      el("p", {}, "平台上的和你上次送出的不一樣。可能是組員改的。現在兩邊都還沒有變。"),
      ...sideBySide(typing ? "專案裡的（你剛剛打的）" : "專案裡的", typing ? form.fields() : PLAN.fields, "平台上的", PLAN.platform),
      el("ul", {}, el("li", {}, el("b", {}, "用專案的"), "：平台上的會換成專案裡的。"),
         el("li", {}, el("b", {}, "用平台的"), `：專案裡的 Agent 設定會換成平台上的。${typing ? "你剛剛打的不會留下來。" : ""}`)),
      ...(failure ? [failedBox(failure)] : [])],
      [cancel, button("用平台的", () => send({choice: "use_platform"})),
       button("用專案的", () => send(typing ? {choice: "save", fields: form.fields()} : {choice: "use_project"}), "main")],
      {focus: cancel});
  },

  done(result){
    if (!result.used) return WINDOWS.edit.done(result);
    const goOn = DO === "edit" ? [button("繼續修改", editAgain, "main")] : [];
    const kept = result.previous ? `原來的留在 ${result.previous}。` : "";
    doneBox(result.used === "project" ? "已經把專案裡的內容送到平台。" : "已經改用平台上的內容。",
            `${kept}如果「${name}」還是照舊的說，請按「新對話」。`, result, undefined, goOn);
  },
};

WINDOWS.typed = {
  heading: () => "Coding Agent 剛剛也改了這個 agent",
  go: "用我打的",
  get working(){ return WINDOWS.edit.working; },
  cannot: "現在不能修改",
  wide: true,
  stays: true,

  // PLAN is the one of the answer to 儲存, or a new one of 修改. PLAN.fields is null when the file is gone.
  open(failure){
    const back = button("回去繼續改", backToEdit), theirs = PLAN.fields;
    show(this.heading(), [
      el("p", {}, theirs ? "你打的字還在。要用哪一種？" : "檔案剛剛不見了。你打的字還在。"),
      ...(theirs ? sideBySide("你打的", form.fields(), "檔案裡的", theirs) : []),
      ...(failure ? [failedBox(failure)] : [])],
      [back, ...(theirs ? [button("用檔案裡的", () => this.useFile())] : []), button("用我打的", () => this.useTyped(), "main")],
      {focus: back});
  },

  // The form gets the file. Nothing is saved before the student presses 儲存.
  useFile(){
    form = EDITED = null;
    sessionStorage.removeItem(KEEP);
    request = null;
    showEdit(asEdit(PLAN));
  },

  useTyped(){
    if (["edit", "typed"].includes(PLAN.window)) return send({choice: "save", fields: form.fields()});
    current = WINDOWS[PLAN.window];   // the platform changed too, and the student did not see that yet
    current.open(null);
  },

  done: result => WINDOWS.edit.done(result),
};

// A plan for the form. Its plan_id is empty, so 儲存 first asks for a new plan and compares everything again.
const asEdit = plan => ({...plan, window: "edit", plan_id: ""});

function showEdit(plan){
  PLAN = plan;
  current = WINDOWS.edit;
  current.prepare(PLAN, {});
  current.open(null);
}

let EDITED = null;   // the plan of the form that the student left for one of these windows

function backToEdit(){ showEdit(EDITED); }

// 修改 once more, after the student chose one of the two versions.
function editAgain(){
  form = EDITED = null;
  saved = false;
  request = null;
  sessionStorage.removeItem(KEEP);
  begin();
}

// A new plan came: the old one was too old, or something changed since then. why: what the student reads about it.
// It never sends anything: the student did not see this content yet.
function openPlan(plan, why){
  if (current === WINDOWS.ask) current.takeBack();
  if (plan.window === "ask") return WINDOWS.ask.put(plan);
  if (plan.window === "ready") form = null;   // the student chose an agent that is there, so the words are not needed
  if (isTyping() && DO === "edit"){
    if (!EDITED || PLAN.window === "edit") EDITED = PLAN;
    PLAN = plan;
    const fileMoved = plan.window === "typed" || !sameFields(plan.fields, EDITED.fields) && !sameFields(plan.fields, form.fields());
    current = fileMoved ? WINDOWS.typed : WINDOWS[plan.window];
    return current.open(null, why);
  }
  PLAN = plan;
  current = WINDOWS[plan.window];
  if (plan.name) name = plan.name;
  openWindow(kept(), why);
}
