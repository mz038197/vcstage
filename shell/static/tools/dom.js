// Helpers for the 我的工具 page and the 確認視窗; VCStage itself uses copyText().
// The text of a tool must only be text: use el(), never innerHTML.

// el("p", {class: "say"}, "text", otherElement). A string child becomes a text node. onclick and so on take a function.
function el(tag, attributes, ...children){
  const made = document.createElement(tag);
  for (const [name, value] of Object.entries(attributes || {}))
    typeof value === "function" ? made[name] = value : made.setAttribute(name, value);
  made.append(...children);
  return made;
}

async function copyText(text){
  try { await navigator.clipboard.writeText(text); return true; }
  catch(e){   // the browser does not give the clipboard to a frame: copy from a hidden text box
    const box = el("textarea", {class: "sr-only"});
    box.value = text;
    document.body.append(box);
    box.select();
    const copied = document.execCommand("copy");
    box.remove();
    return copied;
  }
}

// text: a string, or a function that gives it at the click.
function copyButton(label, text){
  const button = el("button", {class: "save ghost small", type: "button", onclick: async () => {
    button.textContent = await copyText(typeof text === "function" ? text() : text) ? "已複製" : "複製不了，請自己選取文字";
    setTimeout(() => { button.textContent = label; }, 2000);
  }}, label);
  return button;
}
