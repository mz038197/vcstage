// The provider and the model of an agent (shell/agent_model.py). A setting of agent.js: the default of the Space, or a
// provider that the Space has and one of its models. There is no field for an address or a key. The models of a provider
// come only when the student chooses it. When nobody can read them, the student types the name.
const OF_SPACE = "用 Space 的預設";

function makeModel({provider_id, model_name, providers, models, standard, note, details: why}){
  const clean = one => ({provider_id: one.provider_id, model_name: one.model_name || ""});   // null for the default of the Space
  const begin = clean({provider_id, model_name}), now = {...begin};
  const lists = provider_id === null ? {} : {[provider_id]: {models}};   // a provider: {models} or {reading: true}. models null: nobody can read them
  const part = {canChange: providers !== null, onChange: null};
  const isHere = id => (providers || []).some(one => one.id === id);
  const nameOf = id => ((providers || []).find(one => one.id === id) || {name: `編號 ${id}`}).name;
  const textOf = one => one.provider_id === null ? OF_SPACE : `${nameOf(one.provider_id)}${one.model_name ? `，${one.model_name}` : ""}`;
  const isSame = one => one.provider_id === now.provider_id && one.model_name.trim() === now.model_name.trim();
  let locked = false, field = null;

  const option = (value, text, off = false) => { const one = el("option", {value}, text); one.disabled = off; return one; };
  function select(id, options, value, onchange){
    const made = el("select", {id, onchange: () => onchange(made.value)}, ...options);
    made.value = value;
    return made;
  }
  const label = (text, ...inside) => el("label", {class: "fld"}, text, ...inside);
  const unnamed = (...inside) => el("div", {class: "fld"}, ...inside);   // the title 模型 is over it. A field in it has an aria-label
  const changed = () => { if (part.onChange) part.onChange(); };

  const about = el("small", {}), place = el("div", {class: "modelplace"});
  const provider = part.canChange && select("provider", [option("", OF_SPACE, !standard.can),
    ...(provider_id !== null && !isHere(provider_id) ? [option("gone", "原來的不見了，請選一個", true)] : []),
    ...providers.map(one => option(String(one.id), one.name))], "", pick);

  function pick(value){
    now.provider_id = value === "" ? null : Number(value);
    now.model_name = now.provider_id === begin.provider_id ? begin.model_name : "";
    draw();
    changed();
  }

  async function read(id){
    lists[id] = {reading: true};
    const answer = await ask("POST", "/window/models", {provider_id: id});
    lists[id] = answer.ok ? answer : {models: null, says: answer.message};
    if (now.provider_id !== id) return;   // the student chose another one
    draw();
    changed();
  }

  function draw(){
    const id = now.provider_id;
    field = null;
    provider.value = id === null ? "" : isHere(id) ? String(id) : "gone";
    about.textContent = id === null || !standard.can ? standard.text : "";
    if (isHere(id) && !lists[id]) read(id);
    place.replaceChildren(...(isHere(id) ? modelField(lists[id]) : []));
    lock(locked);
  }

  function modelField(list){
    if (list.reading) return [unnamed(el("small", {role: "status"}, "讀取中…"))];
    if (!list.models){
      field = el("input", {id: "model", "aria-label": "模型", "aria-describedby": "model-why", type: "text", autocomplete: "off", placeholder: "例：gemini-2.5-flash",
                           oninput: () => { now.model_name = field.value; changed(); }});
      field.value = now.model_name;
      return [unnamed(field, el("small", {id: "model-why"}, list.says || "讀不到有哪些模型，請自己打名字。")), ...details(list.details)];
    }
    const isLost = now.model_name && !list.models.includes(now.model_name);
    field = select("model", [option("", "請選一個", true), ...(isLost ? [option(now.model_name, `${now.model_name}（找不到了）`)] : []),
      ...list.models.map(name => option(name, name))], now.model_name, value => { now.model_name = value; changed(); });
    field.setAttribute("aria-label", "模型");
    return [unnamed(field)];
  }

  function lock(on){
    locked = on;
    for (const one of [provider, field]) if (one) one.disabled = on;
  }

  const element = el("div", {class: "part"}, el("h2", {}, "模型"),
    ...(note ? [el("p", {}, note)] : []), ...details(why),
    ...(provider ? [el("div", {class: "model"}, label("provider", provider, about), place)] : []));
  if (provider) draw();

  return Object.assign(part, {
    element,
    lock,
    changed: () => !isSame(begin),
    lacks: () => now.provider_id !== null && !now.model_name.trim() ? "還沒有選模型" : "",
    changes: () => ({provider_id: now.provider_id, model_name: now.model_name.trim() || null}),
    start: () => ({...begin}),
    // Of an older plan, or from before F5. A provider that is not there any more cannot be chosen again.
    take(values){
      if (!provider || values.provider_id !== null && !isHere(values.provider_id)) return;
      Object.assign(now, clean(values));
      draw();
    },
    split: mine => isSame(clean(mine)) || provider && (mine.provider_id === null || isHere(mine.provider_id)) ? [mine, null] : [null, mine],
    tell: mine => [`模型：${textOf(mine)}`],
    sides(mine, before){
      if (mine) return isSame(clean(mine)) ? null : [mine, now].map(one => [el("p", {}, "模型：\n", el("mark", {}, textOf(one)))]);
      return isSame(clean(before)) ? null : [now, now].map(one => [el("p", {}, `模型：\n${textOf(one)}`)]);
    },
    focus: what => (what === "model" && field || provider).focus(),
  });
}
