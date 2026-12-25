// agent.js：舞台問 agent 的唯一入口。兩種 agent 來源（Agent Builder 和 PEAS）都用它，網頁不用改。
// 它只是一個 fetch：把問題送到殼層的 POST /api/agent/ask。登入由殼層處理，網頁裡沒有密碼和 key。
// 提問的規則都在殼層（shell/page_question.py）。要改這個檔案，也要一起看那裡。
//
// 用法：
//   const answer = await agent.ask("推薦一個配紅茶的點心", { agent: "海盜店長" });   // 回傳回答的文字
// 一定要直接寫出 agent 的名字，不要用變數。這樣 VCStage 才看得出哪一頁用到誰。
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
//   - agent 不記得上一次的問題，也看不到網頁。需要的資料要寫在問題裡。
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

const agent = {
  async ask(question, { agent: name } = {}) {
    const fail = (message, code) => Object.assign(new Error(message), { code });
    let response;
    try {
      response = await fetch("/api/agent/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: String(question ?? ""), agent: name }),   // no name: JSON leaves agent out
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
};
