# A PEAS agent searches the 參考資料 of the project by words

Status: accepted (VC-664). On 2026-12-27, Vans agreed to a search by words first. It amends ADR 0014 and follows ADR 0019 where it names no difference.

A student wants an agent to answer from the student's own files, for example the rules of a class in a PDF. On Agent Builder, the platform has RAG for this. With PEAS, VCStage has no function for this: `read_file` reads only UTF-8 text, so it cannot read a PDF or a Word file. Without 讀寫檔案, the agent has `read_file` only when the project has a Skill that works, and then it reads only `.peas/skills/`.

## The decision

- **The files are in `.peas/docs/` of the project, and they are in git.** On the screen their name is 參考資料.
- **Each PEAS agent of the project can use all of them, also in a 網頁提問.** There is no tick. It does not depend on 我的工具 or 這台電腦, so it also works when they are off. A change counts at the next use of one of the two tools. The names that the agent gets change with the next message.
- **The agent finds a part by words, without vectors.** VCStage gives it two tools that only read. One searches all 參考資料 for the words that the model chooses, and gives the best parts with the name of the file. The other one reads one file, part by part. The model can search again with other words.
- **VCStage makes the text and does the search on this computer.** No additional model and no additional service takes part. Before a search, VCStage makes different forms of the same character equal (Unicode NFKC, and the radicals that a PDF can have in place of a usual character). It also ignores the letter case, and the spaces and line breaks next to a Chinese character. When no file has the whole word, it looks for parts of it, if it has some, and says so. A part is two characters next to each other, and at least one of them is Chinese, or a whole run of at least two other letters or digits, for example an English word, in a longer text. A Chinese word with only two characters and an English word without punctuation have no parts.
- **The tools have an MCP server of their own on the tool port.** So VansPod does not get them, and `peas-agent-core` does not change.
- **Each message has the names of the 參考資料 that the agent can use, but not their text.** One search gives at most 4,000 characters, and one read gives at most 8,000.
- **The agent says which file an answer comes from.** For a PDF it also gives the page. When it finds nothing, it says that the 參考資料 do not have the answer. It uses its general knowledge only when the student asks for it. These are instructions to the model, so VCStage cannot guarantee them.
- **The files can be PDF, Word (`.docx`), `.txt` and `.md`.** One file has at most 10 MB and 300,000 characters. The agent can use at most 20 files. When the folder has more, the first 20 usable ones in the order of their names count. Only the files directly in the folder count. A text file must be UTF-8. From a Word file, VCStage reads only the main text and the tables, without pictures, headers, footers, comments and text boxes.
- **A file that cannot be used does not stop the agent.** Examples are a scan without text, a file with a password and a file that is too large. The window of the agent shows the reason. When a file breaks during an answer, a search with correct words gives the model the reason, or only a count when the list is long. A read gives it when the model asks for that file. Another process reads each PDF and Word file, for at most 60 seconds. Its text stays in `.vcstage/` as long as the file is in the folder, so VCStage usually reads the same content only one time. After a restart, VCStage tries a file again that took too long.
- **The window of each PEAS agent with an Agent 設定 that works lists the 參考資料 in a part of its own, with 加檔案 and 刪除.** It is not a part of 我的工具. Both count at once, without 儲存. 加檔案 checks the file first, and a file that nobody can use does not get into the folder. A usable file with the same name replaces the old one after a confirmation. 刪除 also asks first. The student or the Coding Agent can also put files into the folder directly.
- **In 模擬模式, 加檔案 and 刪除 change the real files of the project.** The window says so. The agent does not read them there.
- **Next to 加檔案, a short text says that the files go into git and that their text goes to the model.** It also asks the student to add no personal data.
- **VCStage publishes no file in `.peas/docs/`.** So 更新 VCStage and 恢復原本的 do not change this folder (ADR 0011).

## Considered options

- **Only `read_file`, as for the Skills.** Good for a short text file. Rejected: it cannot read a PDF or a Word file. With the default limit of 200 lines, the agent reads a long file page after page, and each round sends all earlier pages again. It can also reach the limit of 10 rounds. With a larger limit, the whole file goes to the model at once.
- **Vectors through `/v1/embeddings` of the router.** They find a part that uses other words than the question. Rejected for now: the teacher must first open an embeddings model for the class session, and a change of this model means that all vectors must be made again. The full text of each file goes to the router before the first question. When the prompt log is on, the router stores this text. The price is not the reason: 100,000 Chinese characters cost about 0.003 US dollars with `text-embedding-3-small`, and about 0.02 with `text-embedding-3-large`.
- **A new package of PEAS, or a change of `peas-agent-core`.** Rejected: only VCStage needs this now. A new list of the PEAS packages means that each student who uses PEAS installs it again, in each project folder on each computer.
- **Keep the files out of git.** Rejected: the group would not have the same files, and a school computer that resets itself would lose them.

## Consequences

- A question with other words than the file can find nothing, for example 「缺席」 when the file says 「請假」. The model must try similar words. In the hands-on test it found the answer to all 5 questions with other words. If this fails often in a class, vectors can take the place of the search behind the same tool.
- The parts that the agent finds go to the router and to the company of the model. The teacher can possibly read them, as ADR 0014 says for the contents of files.
- 刪除 does not take a file out of the older commits of git. If the repo is public, everybody can read the file there.
- Someone who uses the page can possibly get the text of the 參考資料 out of the agent.
- A text in a file can make the agent use a tool that is on, and nobody confirms it first (ADR 0014).
- A question about a whole file with more than about 7,900 characters, such as a summary, needs several reads, and usually several rounds. For a very long file, the agent can reach the limit of 10 rounds.
- The found parts stay in the chat for the model, so later messages cost more until a summary takes their place.
- When another VCStage has the same project folder open, the tool port does not start. Then the agent cannot use the 參考資料, and VCStage says so.
- Each message and each use of one of the two tools reads the files again. With 20 files of the largest size, this takes some seconds.
- With Agent Builder, the folder has no effect.

On 2026-12-27, `pypdf` 7.4.2 read a small Chinese PDF from Chrome, with the right pages and a table. Some characters came out as other Unicode forms, for example in 「活動中心」. This is the reason for NFKC.

The hands-on test on 2026-12-27 used the model `glm-5.3-flash:cloud`, made-up files and one try for each question. The files were a `.docx` and two PDFs from Word, and a `.md`. The larger PDF has 528 pages and about 271,000 characters, and 加檔案 took 11 seconds for it. The agent answered all 10 questions correctly and named the file, and the page for a PDF. To a question that the files do not answer, it said that they do not have it. This is a small test, so it does not show how often the search fails in a class.
