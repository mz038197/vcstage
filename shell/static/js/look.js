// What is wrong in the file of the 外觀 (docs/adr/0023), above the stage. shell/look.py writes the text.

async function loadLookProblem(){
  const r = await getJSON("/api/look");
  if (!r.ok) return;   // another computer, or the local program stopped
  const box = document.getElementById("look-problem"), list = document.createElement("ul");
  for (const text of r.data.items){
    const item = document.createElement("li");
    item.textContent = text;   // it can quote the file
    list.append(item);
  }
  box.replaceChildren(r.data.title, list);
  box.hidden = !r.data.title;
}
