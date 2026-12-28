// The 外觀 of the student (docs/adr/0023): the name and the logo at the top of the menu, and what is wrong in its file.
// shell/look.py reads the file. The colours come with /static/look.css.

let PROJECT_NAME = "VCStage";   // for the tab title. The messages of the program always say VCStage

async function loadLookName(){
  const r = await getJSON("/static/look-name.json");
  if (!r.ok) return;   // the local program stopped
  const {name, logo} = r.data, own = document.getElementById("own-brand"), parts = [];
  PROJECT_NAME = name || "VCStage";
  if (logo){
    const image = document.createElement("img");   // only an image, so nothing in an SVG runs
    image.src = "/static/look-icon";
    image.alt = name ? "" : "VCStage";
    parts.push(image);
  }
  if (name) parts.push(name);   // as text
  own.replaceChildren(...parts);
  own.hidden = !parts.length;
  document.getElementById("wordmark").hidden = !!parts.length;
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
