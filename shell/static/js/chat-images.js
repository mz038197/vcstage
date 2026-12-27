// The 圖片 of the next message, over the message box, and the 圖片 in the chat log. An image is {mime_type, data: base64},
// as in /api/chat and /api/session/open. shrink-image.js makes it. dock.js sends it with the text.

const MOST_IMAGES = 3;   // in one message. shell/chat_images.py has the same number
const NO_IMAGE = "［圖片］";   // in place of an image that nobody can read
let IMAGES = [];         // the images of the next message
let IMAGE_NOTE = "";     // why the last file is not there
let IMAGES_COMING = 0;   // files that the browser still reads: the message waits for them
let IMAGE_QUEUE = Promise.resolve();   // one file after the other, so the images keep the order
const IMAGE_URLS = new Map();   // an image on the screen: its blob: address. The chat log is written again for each piece of a reply

const takesImages = () => sourceHas("images");
const imagesWait = () => takesImages() && (IMAGES_COMING > 0 || IMAGES.length > MOST_IMAGES);   // then the message cannot go

// Put files into the next message. Each way to give a file comes here.
function addImages(files){
  IMAGE_NOTE = "";
  IMAGES_COMING += files.length;
  syncSessions();   // dock.js. It calls syncImages()
  for (const file of files) IMAGE_QUEUE = IMAGE_QUEUE.then(() => addImage(file));
  return IMAGE_QUEUE;
}

async function addImage(file){
  try { if (IMAGES.length < MOST_IMAGES) IMAGES.push(await shrinkImage(file)); }
  catch(e){ IMAGE_NOTE = "打不開這張圖片。請換一張，再試一次。"; }
  IMAGES_COMING -= 1;
  syncSessions();
}

function removeImage(at){
  IMAGES.splice(at, 1); IMAGE_NOTE = "";
  syncSessions();
  document.getElementById("dmsg").focus();
}

// The images for the message that goes now. The message box has none after it.
function takeImages(){
  if (!takesImages()) return [];
  const taken = IMAGES;
  IMAGES = []; IMAGE_NOTE = "";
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
  add.hidden = !takesImages();
  add.disabled = stopped || IMAGES.length + IMAGES_COMING >= MOST_IMAGES;
  const note = IMAGES_COMING ? "正在準備圖片…" : IMAGES.length > MOST_IMAGES ? `一則訊息最多 ${MOST_IMAGES} 張圖片。請先拿掉幾張。` : IMAGE_NOTE;
  tray.hidden = !takesImages() || !(IMAGES.length || note);
  tray.innerHTML = IMAGES.map((image, i) => `<span class="thumb"><img src="${esc(imageUrl(image))}" alt="圖片 ${i + 1}"><button type="button"
    title="拿掉這張圖片" aria-label="拿掉圖片 ${i + 1}" onclick="removeImage(${i})">&times;</button></span>`).join("") + (note ? `<p role="status">${esc(note)}</p>` : "");
}

function wireImages(){
  const input = document.getElementById("image-file");
  document.getElementById("image-add").onclick = () => input.click();
  input.onchange = () => {
    const files = [...input.files];
    input.value = "";   // the student can choose the same file again
    return addImages(files);
  };
}
