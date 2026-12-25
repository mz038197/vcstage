// The question before the change to PEAS (shell/agents_that_stay.py): which agents cannot work there, and the pages that use
// them. It shows in step 1, under the two choices. Nothing changed yet. Other people wrote the names: esc() them.
let SOURCE_ASKS = null;   // {source, error, agents}, or null

function sourceQuestion(){
  if (!SOURCE_ASKS) return "";
  const rows = SOURCE_ASKS.agents.map(({name, pages, why}) => `<li><span class="who">${esc(name)}${why ? `<small>${esc(why)}</small>` : ""}</span>
    <span class="no">${pages.length ? `用在：${pages.map(esc).join("、")}` : "沒有找到用它的網頁"}</span></li>`).join("");
  return `<div class="note" role="alert" id="source-asks"><p>${esc(SOURCE_ASKS.error)}</p>${rows ? `<ul class="people">${rows}</ul>` : ""}
    <p>確定要換嗎？</p><div class="row"><button class="save ghost small" id="source-no" onclick="answerSource(false)">取消</button>
      <button class="save small" id="source-yes" onclick="answerSource(true)" ${SENDING || SOURCE_BUSY ? "disabled" : ""}>換過去</button></div></div>`;
}

function answerSource(yes){
  const {source} = SOURCE_ASKS;
  if (yes) return chooseSource(source, true);
  SOURCE_ASKS = null;
  renderSettings();
  document.getElementById(`source-${sourceId()}`)?.focus();
}
