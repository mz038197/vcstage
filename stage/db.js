// db.js：舞台讀寫資料庫的唯一入口。
// 它只是一個 fetch：把 SQL 和參數送到殼層的 POST /api/db/sql。
// 資料庫的規則都在殼層（shell/db.py）。不要改這個檔案。
//
// 用法：
//   const rows = await db.sql("SELECT * FROM notes WHERE done = ?", [0]);   // 讀取：回傳 rows
//   const { changes, lastId } = await db.sql("INSERT INTO notes (text) VALUES (?)", ["買牛奶"]);   // 修改
// 失敗時丟出 Error，訊息是殼層的中文說明。

const db = {
  async sql(sql, params = []) {
    const response = await fetch("/api/db/sql", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sql, params }),
    });
    const result = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(result.detail || result.error || `資料庫請求失敗（HTTP ${response.status}）`);
    }
    return "rows" in result ? result.rows : { changes: result.changes, lastId: result.lastId };
  },
};
