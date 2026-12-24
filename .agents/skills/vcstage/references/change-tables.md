# 改資料表：新增一個 Migration

新增資料表、新增欄位，或加入專案一開始就需要的資料（例如點心菜單），都用一個新的 Migration。

1. 列出 `stage/db/migrations/` 裡的檔案，找出最大的編號。
2. 新增一個檔案，檔名是「下一個編號_英文短名.sql」，編號用三位數，例如 `002_orders.sql`。
3. 在第一行寫一行 `--` 註解，說明這個 Migration 做什麼。
4. 寫 SQL，例如 `CREATE TABLE`、`ALTER TABLE ... ADD COLUMN`，和一開始就需要的 `INSERT`。
5. 執行 `uv run --no-sync db "SELECT * FROM 新的資料表"`。後端在這句 SQL 之前，自動套用新的 Migration。
6. 如果出現錯誤，錯誤會說出 Migration 的檔名和原因。修正你新增的這個檔案，再執行第 5 步。

完成條件：第 5 步的查詢成功，看得到新的資料表或欄位。

## 規則

- 已經套用的 Migration 不會再執行，所以修改不會改到資料庫，只會讓資料庫和 Migration 不一樣。要再改資料表，就再新增一個 Migration。
- 保留學生的資料。新增欄位用 `ALTER TABLE ... ADD COLUMN`。如果要重建資料表，先把舊的資料複製到新的資料表。
- 如果錯誤說兩個 Migration 的編號一樣，告訴學生。把還沒套用的那一個改成下一個編號。

## 重建資料庫

`uv run app --reset-db` 會刪除全部的資料，再用 Migration 重新建立資料庫。只有在資料庫壞掉時，才告訴學生有這個指令。由學生決定要不要執行。學生決定前，先告訴學生：git 只找得回 commit 過的資料，上一次 commit 以後新增或修改的資料會不見。例如早上 commit，下午收 20 筆訂單再重建，那 20 筆就找不回來。重建前，請學生先關掉 `uv run app`，再把 `stage/db/` 整個資料夾複製到專案資料夾外面。Remote Agent 的對話在 `uv run app` 的網頁裡，關掉就看不到，所以要先把步驟和指令一次說完。

## 用 git 還原 app.db

app 寫到一半當掉時，`stage/db/` 會留下暫存檔 `app.db-journal`。它還在時，不可以直接用 git 還原 `app.db`：下一次開資料庫時，SQLite 會把暫存檔的舊內容寫進還原後的檔案，資料庫就壞了。`git status` 不會列出這個暫存檔。

1. 先告訴學生：還原會回到上一次 commit，以後新增或修改的資料會不見。等學生同意。
2. 請學生關掉 `uv run app` 和打開 `app.db` 的外部工具，再把 `stage/db/` 整個資料夾複製到專案資料夾外面。
3. 執行 `uv run --no-sync db "SELECT 1"`。SQLite 會自己復原寫到一半的資料，並刪除暫存檔。如果它說 `app.db` 壞了，繼續做第 4 步。如果是其他的錯誤，照訊息修好，再做一次這一步。如果它成功，查一次資料。資料正常就停在這裡，不用還原。
4. 還是要還原時，確認 `stage/db/app.db-journal` 不在了。如果還在，刪掉它，並馬上做第 5 步。只刪暫存檔、不還原，資料庫也會壞。
5. 執行 `git checkout HEAD -- stage/db/app.db`。

Remote Agent 一樣要先把這些步驟和指令一次說完，再請學生關掉 app。
