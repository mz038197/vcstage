// The 圖片 of the next message, over the message box, and the 圖片 in the chat log. An image is {mime_type, data: base64},
// as in /api/chat and /api/session/open. shrink-image.js makes it. dock.js sends it with the text.

const MOST_IMAGES = 3;   // in one message. shell/chat_images.py has the same number
const LARGEST_IMAGE = 20 * 1024 * 1024;   // bytes of the file of the student. chat_images.py has the same number for the new JPEG
const ONLY_IMAGES = "請看這張圖片。";   // the text of a message that has only images, as in chat_images.py
const DROP_PLACE_MS = 600;   // the browser tells about a drag again and again, also when the mouse does not move
const NO_IMAGE = "［圖片］";   // in place of an image that nobody can read
let IMAGES = [];         // the images of the next message
let IMAGE_PROBLEMS = []; // the files that are not there: {why: a key of WHY_NOT, name}
let IMAGES_COMING = 0;   // files that the browser still reads: the message waits for them
let IMAGE_QUEUE = Promise.resolve();   // one file after the other, so the images keep the order
const IMAGE_URLS = new Map();   // an image on the screen: its blob: address. The chat log is written again for each piece of a reply

const takesImages = () => sourceHas("images");
const imagesWait = () => takesImages() && (IMAGES_COMING > 0 || IMAGES.length > MOST_IMAGES);   // then the message cannot go
const hasImages = () => takesImages() && IMAGES.length > 0;
let NO_CHAT = false;     // nobody can write a message now
const canAddImages = () => takesImages() && !NO_CHAT && !document.body.classList.contains("needs-login");

// Why a file is not there, and what the student can do. files: "「a.png」", or "「a.png」等 3 個檔案".
const WHY_NOT = {
  kind: files => `${files}的格式不能用。請另存成 JPG，再放一次。`,
  large: files => `${files}太大，一張最多 ${LARGEST_IMAGE / 1024 / 1024} MB。請換一張小一點的。`,
  broken: files => `${files}打不開。請換一張，再試一次。`,
  over: () => `一則訊息最多 ${MOST_IMAGES} 張圖片，其他的沒有放進去。`,
};

// Put files into the next message. Each way to give a file comes here.
function addImages(files){
  forgetProblems();
  IMAGES_COMING += files.length;
  syncSessions();   // dock.js. It calls syncImages()
  for (const file of files) IMAGE_QUEUE = IMAGE_QUEUE.then(() => addImage(file));
  return IMAGE_QUEUE;
}

async function addImage(file){
  let why;
  try {
    why = await whyNot(file) || (IMAGES.length >= MOST_IMAGES ? "over" : "");
    if (!why) IMAGES.push(await shrinkImage(file));
  } catch(e){ why = "broken"; }   // also a folder, and a file that is gone
  if (why) IMAGE_PROBLEMS.push({why, name: file.name});
  IMAGES_COMING -= 1;
  syncSessions();
}

// The content decides: a name can have the wrong ending, and then the type of the browser is wrong too, or empty.
async function whyNot(file){
  const start = String.fromCharCode(...new Uint8Array(await file.slice(0, 12).arrayBuffer()));
  if (/^(\xff\xd8\xff|\x89PNG\r\n\x1a\n|RIFF[^]{4}WEBP)/.test(start)) return file.size > LARGEST_IMAGE ? "large" : "";
  const otherKind = /^([^]{4}ftyp|GIF8|BM|II\*\0|MM\0\*)/.test(start);   // HEIC and AVIF, GIF, BMP, TIFF
  return !otherKind && /^image\/(jpeg|png|webp)$/.test(file.type) ? "broken" : "kind";
}

// While files are on their way, their reasons stay.
function forgetProblems(){ if (!IMAGES_COMING) IMAGE_PROBLEMS = []; }

function removeImage(at){
  IMAGES.splice(at, 1); forgetProblems();
  syncSessions();
  document.getElementById("dmsg").focus();
}

// One line for each kind of problem.
function problemsText(){
  return Object.keys(WHY_NOT).map(why => {
    const names = IMAGE_PROBLEMS.filter(one => one.why === why).map(one => one.name);
    return names.length ? WHY_NOT[why](`「${names[0]}」${names.length > 1 ? `等 ${names.length} 個檔案` : ""}`) : "";
  }).filter(Boolean).join("\n");
}

// The images for the message that goes now. The message box has none after it.
function takeImages(){
  if (!takesImages()) return [];
  const taken = IMAGES;
  IMAGES = []; IMAGE_PROBLEMS = [];
  return taken;
}

// The message did not go: its images come before the ones that the student added after it.
function giveImagesBack(images){ IMAGES = [...images, ...IMAGES]; }

function imageUrl(image){
  if (!IMAGE_URLS.has(image)){
    const bytes = Uint8Array.from(atob(image.data), sign => sign.charCodeAt(0));
    IMAGE_URLS.set(image, URL.createObjectURL(new Blob([bytes], {type: image.mime_type})));
  }
  return IMAGE_URLS.get(image);
}

// The browser keeps the content of each address until someone takes it back.
function forgetOldImages(){
  const used = new Set([...IMAGES, ...CHAT.flatMap(m => m.images || [])]);
  for (const [image, url] of IMAGE_URLS) if (!used.has(image)){ URL.revokeObjectURL(url); IMAGE_URLS.delete(image); }
}

// The images of a message in the chat log. null: nobody can read this one.
function imagesInChat(images){
  if (!images || !images.length) return "";
  const one = (image, i) => image ? `<img src="${esc(imageUrl(image))}" alt="圖片 ${i + 1}" onerror="this.replaceWith('${NO_IMAGE}')">` : `<span>${NO_IMAGE}</span>`;
  return `<span class="images">${images.map(one).join("")}</span>`;
}

// stopped: nobody can write a message now. syncSessions() in dock.js calls this after each change.
function syncImages(stopped){
  const add = document.getElementById("image-add"), tray = document.getElementById("image-tray");
  NO_CHAT = stopped;
  add.hidden = !takesImages();
  add.disabled = stopped || IMAGES.length + IMAGES_COMING >= MOST_IMAGES;
  add.title = IMAGES.length >= MOST_IMAGES ? `一則訊息最多 ${MOST_IMAGES} 張圖片` : "選圖片，也可以貼上或拖進來";
  const note = IMAGES_COMING ? "正在準備圖片…" : IMAGES.length > MOST_IMAGES ? `一則訊息最多 ${MOST_IMAGES} 張圖片。請先拿掉幾張。` : problemsText();
  tray.hidden = !takesImages() || !(IMAGES.length || note);
  tray.innerHTML = IMAGES.map((image, i) => `<span class="thumb"><img draggable="false" src="${esc(imageUrl(image))}" alt="圖片 ${i + 1}"><button type="button"
    title="拿掉這張圖片" aria-label="拿掉圖片 ${i + 1}" onclick="removeImage(${i})">&times;</button></span>`).join("") + (note ? `<p role="status">${esc(note)}</p>` : "");
}

// ---------- a file that is dragged over the page, and paste
const bringsFiles = ev => [...ev.dataTransfer.types].includes("Files");   // else it is text or a link: nothing changes

let DROP_TIMER = null;
function showDropPlace(show){
  clearTimeout(DROP_TIMER);
  document.getElementById("image-drop").hidden = !show || !canAddImages();
  if (show) DROP_TIMER = setTimeout(showDropPlace, DROP_PLACE_MS, false);   // no event says for sure that the drag left the page
}

// Everywhere on the page, also with no images: else the browser opens the file.
function dragFiles(ev){
  if (!bringsFiles(ev)) return;
  ev.preventDefault();
  const here = canAddImages() && document.getElementById("chatpane").contains(ev.target);
  const dropped = ev.type === "drop";
  ev.dataTransfer.dropEffect = here ? "copy" : "none";
  showDropPlace(!dropped);
  if (!dropped || !here || !ev.dataTransfer.files.length) return;
  addImages([...ev.dataTransfer.files]);
  document.getElementById("dmsg").focus();
}

// The stage tells this page nothing about a drag over it. This only shows the place in the chat: the drag and the drop
// belong to the page of the student. main.js calls it for each page.
function noteDragOfStage(){
  const page = document.getElementById("stage").contentDocument;   // the same origin
  page?.addEventListener("dragover", dragOverStage, true);
}
function dragOverStage(ev){ if (bringsFiles(ev)) showDropPlace(true); }

// Word and Excel give the text and also a picture of it: then it is text, as before.
function pasteImages(ev){
  const files = [...ev.clipboardData.files];
  if (!files.length || !canAddImages() || ev.clipboardData.getData("text/plain").trim()) return;
  ev.preventDefault();
  addImages(files);
}

function wireImages(){
  const input = document.getElementById("image-file");
  document.getElementById("image-add").onclick = () => input.click();
  input.onchange = () => {
    const files = [...input.files];
    input.value = "";   // the student can choose the same file again
    return addImages(files);
  };
  for (const name of ["dragenter", "dragover", "drop"]) window.addEventListener(name, dragFiles);
  document.getElementById("chatpane").addEventListener("paste", pasteImages);
}
