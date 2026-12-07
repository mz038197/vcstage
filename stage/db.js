// db.js：舞台讀寫資料庫的唯一入口。
// 它只是一個 fetch：把 SQL 和參數送到殼層的 POST /api/db/sql。
// db.watch 只是聽殼層的事件串流 /api/stage/events 裡的 db-change。
// 資料庫的規則都在殼層（shell/db.py）。要改這個檔案，也要一起看 shell/server.py 的 /api/db/sql。
//
// 用法：
//   const rows = await db.sql("SELECT * FROM notes WHERE done = ?", [0]);   // 讀取：回傳 rows
//   const { changes, lastId } = await db.sql("INSERT INTO notes (text) VALUES (?)", ["買牛奶"]);   // 修改
//   db.watch(showNotes);   // app.db 的資料一改（網頁、uv run db、Remote Agent 或 Coding Agent、外部工具），就呼叫 showNotes
// 失敗時丟出 Error，訊息是殼層的中文說明。
// 改資料的 SQL 加上 RETURNING 時，回傳 rows（和讀取一樣）。

const db = {
  // 每次 app.db 的資料改變，就呼叫 callback（沒有參數）。在 callback 裡重新查詢，再重畫畫面。
  // 回傳一個函式，呼叫它就不再通知。
  watch(callback) {
    if (!db._events) {
      db._watchers = new Set();
      db._events = new EventSource("/api/stage/events");
      db._events.addEventListener("db-change", () => db._watchers.forEach(watcher => watcher()));
    }
    db._watchers.add(callback);
    return () => db._watchers.delete(callback);
  },

  async sql(sql, params = []) {
    const response = await fetch("/api/db/sql", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sql, params }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {   // the shell's Chinese text is in detail
      throw new Error(typeof result.detail === "string" ? result.detail : `資料庫請求失敗（HTTP ${response.status}）`);
    }
    return "rows" in result ? result.rows : { changes: result.changes, lastId: result.lastId };
  },
};
