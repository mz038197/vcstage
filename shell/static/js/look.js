// The 外觀 of the student (docs/adr/0023): the name and the logo at the top of the menu, and what is wrong in its file.
// shell/look.py reads the file. The colours come with /static/look.css. look-live.js sees when the 外觀 changes.

let PROJECT_NAME = "VCStage";   // for the tab title. The messages of the program always say VCStage
let NAME_READ = 0;              // only the newest read counts

// version: of a new 外觀. In the address of the logo it makes the browser read the image again.
async function loadLookName(version = ""){
  const read = ++NAME_READ;
  const r = await getJSON("/static/look-name.json");
  if (!r.ok) return;   // the local program stopped
  const {name, logo} = r.data, own = document.getElementById("own-brand"), parts = [];
  if (logo){
    const image = document.createElement("img");   // only an image, so nothing in an SVG runs
    image.src = "/static/look-icon" + (version && "?" + version);
    image.alt = name ? "" : "VCStage";
    parts.push(image);
    if (version) await image.decode().catch(() => {});   // the old logo stays until the new one is there
  }
  if (read !== NAME_READ) return;
  PROJECT_NAME = name || "VCStage";
  if (name) parts.push(name);   // as text
  own.replaceChildren(...parts);
  own.hidden = !parts.length;
  document.getElementById("wordmark").hidden = !!parts.length;
}

async function newLookInMenu(version){
  await loadLookName(version);
  showTitle();
  await loadLookProblem();
}

// What is wrong, above the stage.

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
