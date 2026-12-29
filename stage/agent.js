// agent.js：舞台問 agent 的唯一入口。兩種 agent 來源（Agent Builder 和 PEAS）都用它，網頁不用改。
// 它把問題和圖片送到殼層的 POST /api/agent/ask。登入由殼層處理，網頁裡沒有密碼和 key。
// 提問的規則都在殼層（shell/page_question.py）。要改這個檔案，也要一起看那裡。
//
// 用法：
//   const answer = await agent.ask("推薦一個配紅茶的點心", { agent: "海盜店長" });   // 回傳回答的文字
//   const answer = await agent.ask("這份作業哪裡錯了？", { agent: "作業老師", images: [file] });   // 和圖片一起問
//   const agents = await agent.list();   // 這個專案可以問的 agent：[{ name, purpose, made_by_agent }, …]
// 固定的角色，直接寫出 agent 的名字，不要用變數。這樣 VCStage 才看得出哪一頁用到誰。從 agent.list() 來的名字可以用變數。
// 失敗時丟出 Error：message 是可以直接給學生看的中文說明，code 給程式判斷（例如 "busy"）。
//
// 規則：
//   - 只在使用者按了以後才問。不可以在打開網頁時或用計時器自動問。
//   - 一次只問一個。上一個還沒回答時，code 是 "busy"。
//   - 等待時讓按鈕不能按，並顯示正在想。回答可能要等一兩分鐘，而且一次全部出現。
//   - 最多等 3 分鐘，超過時 code 是 "time_limit"。使用者離開或重新整理網頁時，提問就停止。
//   - 失敗時不可以自動再問：agent 可能已經做了一部分。
//   - 問不到這個 agent 時，message 只有一句話，原因和下一步在 VCStage 的右邊。code 是其中一個：
//     "agent_not_created"（Agent Builder：Agent 設定寫好了，還沒有建立。PEAS：Agent 設定寫錯了）、"agent_not_found"、
//     "agent_no_access"、"agent_no_app"、"no_name"（沒有寫要問誰）、"no_list"（專案還沒有 agent 名單）。
//   - 這幾個 code 的 message 自己寫出下一步："not_logged_in"（Agent Builder 還沒登入）、
//     "not_linked"（PEAS 沒有可以用的課堂金鑰）、"source_closed"（PEAS 現在不能用，例如還沒有安裝）。
//   - 回答用 textContent 顯示。不可以用 innerHTML，也不可以當成程式執行。
//   - agent 不記得上一次的問題和圖片，也看不到網頁。需要的資料要寫在問題裡，圖片要再送一次。
//
// agent 清單（agent.list）：
//   - 角色會變多變少，或要讓人自己選問誰時用它。
//   - name 是名字，purpose 是用途，made_by_agent 是 true 時，它是由 agent 建立的。還沒有 agent 時是空的清單。
//   - 它不會問 agent，所以打開網頁時就可以拿。它不會自己更新，要新的就再拿一次。
//   - name 和 purpose 用 textContent 顯示，不可以用 innerHTML：它們可能是別人或 agent 寫的。
//   - 失敗時和 agent.ask 一樣丟出 Error。
//
// 圖片（images，可以省略）：
//   - 它是 File 或 Blob 的清單，例如 [...input.files]，或用鏡頭拍的照片。
//   - 一次最多 3 張，JPG、PNG 或 WebP，一個檔案最大 20 MB。
//   - 這裡先把圖片縮到長邊最多 1600 像素，轉正，存成新的 JPEG。所以拍攝地點不會送出去。
//   - 超過 3 張，或有一張不能用時，整次都不送。code 是 "bad_images"，message 有原因和下一步。
//   - 有圖片的提問失敗，而且模型可能看不懂圖片時，code 是 "images_refused"，message 有下一步。
//   - 只有圖片、沒有問題時，agent 收到「請看這張圖片。」。
//   - 回答以後，VCStage 會刪掉圖片，不留在專案裡。
//
// 例子：
//   button.onclick = async () => {
//     button.disabled = true;
//     output.textContent = "店長正在想…";
//     try {
//       output.textContent = await agent.ask("推薦一個配紅茶的點心", { agent: "海盜店長" });
//     } catch (e) {
//       output.textContent = e.message;
//     } finally {
//       button.disabled = false;
//     }
//   };

const agent = (() => {   // one name only: a page can use each other name
  const fail = (message, code) => Object.assign(new Error(message), { code });

  // --- 圖片. The same rules and texts as in shell/chat_images.py, and the same way as shell/static/js/shrink-image.js.
  const MOST_IMAGES = 3;
  const LARGEST_IMAGE = 20 * 1024 * 1024;   // bytes of the file
  const IMAGE_SIDE = 1600;   // pixels of the long side, at most. A smaller image does not grow
  const IMAGE_QUALITY = 0.9;
  const TOO_MANY = `一則訊息最多 ${MOST_IMAGES} 張圖片。請拿掉幾張，再送一次。`;
  const WRONG_KIND = "這種圖片不能用。請另存成 JPG，再選一次。";
  const TOO_LARGE = `圖片太大，一張最多 ${LARGEST_IMAGE / 1024 / 1024} MB。請換一張小一點的。`;
  const BROKEN = "打不開這張圖片。請換一張，再試一次。";

  // Gives [{mime_type, data: base64}]. When one image is not usable, it throws, so nothing goes.
  async function prepareImages(given) {
    try {
      const files = [...given];   // also a FileList. What is no list throws
      if (files.length > MOST_IMAGES) throw fail(TOO_MANY, "bad_images");
      const images = [];
      for (const file of files) {
        const why = await whyNot(file);
        if (why) throw fail(why, "bad_images");
        images.push(await shrinkImage(file));
      }
      return images;
    } catch (e) {   // also a file that is gone, and one that the browser cannot open
      throw e.code === "bad_images" ? e : fail(BROKEN, "bad_images");
    }
  }

  // The content decides: a name can have the wrong ending, and then the type of the browser is wrong too, or empty.
  async function whyNot(file) {
    const start = String.fromCharCode(...new Uint8Array(await file.slice(0, 12).arrayBuffer()));
    if (/^(\xff\xd8\xff|\x89PNG\r\n\x1a\n|RIFF[^]{4}WEBP)/.test(start)) return file.size > LARGEST_IMAGE ? TOO_LARGE : "";
    const otherKind = /^([^]{4}ftyp|GIF8|BM|II\*\0|MM\0\*)/.test(start);   // HEIC and AVIF, GIF, BMP, TIFF
    return !otherKind && /^image\/(jpeg|png|webp)$/.test(file.type) ? BROKEN : WRONG_KIND;
  }

  // The new JPEG has only the picture: not the place where a photo was taken, and nothing else from the camera.
  async function shrinkImage(file) {
    const bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });   // of an animation, the first picture
    try {
      const scale = Math.min(1, IMAGE_SIDE / Math.max(bitmap.width, bitmap.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      const pen = canvas.getContext("2d");
      pen.fillStyle = "#fff";   // a JPEG has no transparent parts: without this they are black
      pen.fillRect(0, 0, canvas.width, canvas.height);
      pen.imageSmoothingQuality = "high";
      pen.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      const [head, data] = canvas.toDataURL("image/jpeg", IMAGE_QUALITY).split(",");
      if (head !== "data:image/jpeg;base64" || !data) throw new Error("no image");
      return { mime_type: "image/jpeg", data };
    } finally { bitmap.close(); }
  }

  return {
    async ask(question, { agent: name, images: given } = {}) {
      const images = await prepareImages(given ?? []);
      let response;
      try {
        response = await fetch("/api/agent/ask", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          // JSON leaves out what is undefined: no name, and no images
          body: JSON.stringify({ question: String(question ?? ""), agent: name, images: images.length ? images : undefined }),
        });
      } catch {   // VCStage does not run, or it stopped during the question
        throw fail("連不到本機程式，請確認終端機裡的程式還在執行。agent 可能已經做了一部分。", "network");
      }
      const result = await response.json().catch(() => ({}));
      if (!response.ok || typeof result.answer !== "string") {   // the shell's Chinese text is in error
        throw fail(result.error || `問 agent 失敗（HTTP ${response.status}）。`, result.code || "agent_error");
      }
      return result.answer;
    },

    async list() {
      let response;
      try {
        response = await fetch("/api/agent/list");
      } catch {
        throw fail("連不到本機程式，請確認終端機裡的程式還在執行。", "network");
      }
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !Array.isArray(result.agents)) {
        throw fail(result.error || `拿不到 agent 清單（HTTP ${response.status}）。`, result.code || "agent_error");
      }
      return result.agents;
    },
  };
})();
