// The pages that do not say which agent they ask (docs/design/make-agent.md, sections 10.1 to 10.3): the lines under the list
// of step 2, and the window of 改問別人. The backend reads the pages.
// The titles and the names come from files of other people: esc() them.

const PAGES_SHOWN = 3;
const PAGES_OPEN = {};   // which long lists of pages the student opened

// The titles of the pages. After 3 of them comes a button for the others. key: one text for each list of pages.
function pageTitles(pages, key){
  const open = !!PAGES_OPEN[key], more = pages.length - PAGES_SHOWN;
  return pages.slice(0, open ? pages.length : PAGES_SHOWN).map(page => esc(page.title)).join("、")
    + (more > 0 ? ` <button type="button" class="morepages" data-pages="${esc(key)}" aria-expanded="${open}"
        onclick="togglePages(this.dataset.pages)">${open ? "收起來" : `還有 ${more} 頁`}</button>` : "");
}

function togglePages(key){
  PAGES_OPEN[key] = !PAGES_OPEN[key];
  renderProjectAgents();
  [...document.querySelectorAll("#project-agents .morepages")].find(button => button.dataset.pages === key)?.focus();
}

// The lines under the list. ready: the student is logged in.
function otherPages(ready){
  const {unnamed, unclear, unreadable} = SET.pages || {unreadable: []};
  return (unnamed ? `<div class="asks"><p>有 ${unnamed.pages.length} 頁沒有寫要問誰：${pageTitles(unnamed.pages, "no name")}。${
      unnamed.default ? `現在問的是「${esc(unnamed.default)}」。` : "還沒有選要問誰。"}</p>
      ${ready ? `<button class="save ghost small" id="choose-unnamed" onclick="chooseForUnnamed()">${unnamed.default ? "改問別人" : "選一個"}</button>` : ""}</div>` : "")
    + (unclear ? `<div class="asks"><p>有 ${unclear.pages.length} 頁看不出問誰：${pageTitles(unclear.pages, "not clear")}。請把這句話貼給 Coding Agent：
      <q>${esc(unclear.say)}</q></p><button class="save ghost small" onclick="copyForAgent(this, SET.pages.unclear.say)">複製這句話</button></div>` : "")
    + (unreadable.length ? `<p class="small">這些檔案超過 1 MB 或讀不到，所以沒有看：${unreadable.map(esc).join("、")}。</p>` : "");
}

// 改問別人: only the default of agents.json changes.
function chooseForUnnamed(rows = SET.project, {pages, default: now} = SET.pages.unnamed){
  chooseAgent({
    title: "沒有寫要問誰的網頁，要問哪一個？",
    text: pages.length ? `有 ${pages.length} 頁：${pages.map(page => page.title).join("、")}。` : "",
    agents: rows.filter(a => a.listed && a.can_chat), now,
    choose: async a => {
      const r = await postJSON("/api/project-agents/unnamed", {name: a.name});
      if (r.status === 401) handleAuthFail(r);
      else if (r.ok) { projectFilesChanged(); loadPageHint(); }   // do not wait for the watcher
      return r.ok || r.status === 401 ? "" : r.data.error || "沒有改。請再試一次。";
    }});
}

// A window with a list of agents. now: the name of the one that is chosen already.
// choose(agent) does the work. It gives the text of a problem, or "" and then the window closes.
function chooseAgent({title, text, agents, now, choose}){
  const box = document.createElement("dialog"), opener = document.activeElement?.id;
  box.className = "choose";
  box.setAttribute("aria-labelledby", "choose-title");
  box.innerHTML = `<form><h2 id="choose-title">${esc(title)}</h2><p>${esc(text)}</p>
    ${agents.length ? `<div class="choices" role="radiogroup" aria-labelledby="choose-title">${agents.map((a, i) =>
      `<label class="pick"><input type="radio" name="choose" value="${i}" ${a.name === now ? "checked" : ""}>
        <span><b>${esc(a.name)}</b>${numberOf(a)}${a.purpose ? `<small>${esc(a.purpose)}</small>` : ""}</span></label>`).join("")}</div>`
      : `<p>現在沒有可以選的 agent。</p>`}
    <p class="msgline err" role="alert"></p>
    <div class="row"><button type="button" class="save ghost">取消</button><button class="save" disabled>就選它</button></div></form>`;
  const form = box.querySelector("form"), [cancel, ok] = box.querySelectorAll(".row button");
  const chosen = () => agents[form.elements.choose?.value];
  let working = false;
  form.onchange = () => { ok.disabled = !chosen() || chosen().name === now; };
  form.onsubmit = async ev => {
    ev.preventDefault();
    if (working || ok.disabled) return;
    working = ok.disabled = cancel.disabled = true;
    const problem = await choose(chosen());
    working = ok.disabled = cancel.disabled = false;
    if (!problem) return box.close();
    box.querySelector(".err").textContent = problem;
  };
  cancel.onclick = () => box.close();
  box.oncancel = ev => { if (working) ev.preventDefault(); };
  box.onkeydown = ev => { if (ev.key === "Escape") ev.stopPropagation(); };   // it closes only this window, not the settings
  box.onclose = () => { box.remove(); document.getElementById(opener)?.focus(); };
  document.body.append(box);
  box.showModal();
}
