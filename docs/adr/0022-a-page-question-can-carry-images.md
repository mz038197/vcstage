# A 網頁提問 can carry 圖片, and VCStage keeps none of them

Status: accepted (VC-681). It amends ADR 0008 and ADR 0021. On 2026-12-28, Vans decided three points: who can send a 圖片, that VCStage keeps none, and that there is no reminder. Comments on VC-681 record this. The other rules come from the team.

A student wants to make a page that shows a picture to an agent, for example 「拍作業，AI 幫我看」. Before this decision, `agent.ask` sent only text. ADR 0021 added the 圖片 only to the chat on the right.

## The decision

- **The page gives the 圖片 to `agent.ask`, with the question.** This works with both agent 來源. A page that gives no 圖片 works as before.
- **The limits are the ones of the chat (ADR 0021).** One 網頁提問 has at most 3 圖片, as JPG, PNG or WebP, and a file has at most 20 MB. `stage/agent.js` makes a large image smaller and writes each image again as a JPEG, so the place where a photo was taken does not go along. The shell checks the images again.
- **When one 圖片 is not usable, or there are more than 3, nothing goes to the agent.** The page gets an error with a Chinese text that it can show. VCStage never leaves out a 圖片 in silence.
- **A question with only 圖片 gets the text 「請看這張圖片。」,** as in the chat.
- **Only the computer that runs VCStage can send a 圖片.** This is the rule of ADR 0007 for each 網頁提問. A classmate or a phone that opens the page with `--host` sees the page, and gets the usual sentence after a click that asks the agent. A photo from a phone must first go to the computer. The page can also use the camera of the computer.
- **VCStage deletes the 圖片 after the 網頁提問 ends,** also after an error, at the time limit or when the page goes away. With Agent Builder, the student does not wait for this. With PEAS, VCStage deletes the files just before the page gets the answer or the error of the agent, and this normally takes a very short time. At the time limit, the page does not wait. The next 網頁提問 does not know the 圖片, so the page must send it again.
  - With PEAS, the 圖片 are in a temporary folder in `.vcstage/` while the agent works. When VCStage starts, it deletes what a crash or a failed delete left there, but only after 10 minutes without a change, because another VCStage can use the same project. Newer 圖片 stay until a later start.
  - With Agent Builder, VCStage deletes the 圖片 from the platform first, and then the Session. When VCStage cannot read the events of the `page-` Session, or cannot delete a 圖片 that it finds there, it keeps this Session, because it finds the names of the 圖片 only in these events. When the events show no 圖片, VCStage deletes the Session. The cleanup after a later login tries both again. The student sees no message about this.
- **The page saves a 圖片 only when the student asks for it,** for example for an album. Before that, the Coding Agent tells the student who can see it: `stage/` and its database are in git, and classmates can open them with `--host`.
- **VCStage shows no reminder about personal data, and the Coding Agent does not add one by itself.** This is the same as in the chat. The student can ask for one.
- **VCStage does not check before the question if the model can see images.** When the question fails before the agent wrote text or used a tool, and the error shows that the model possibly refused the 圖片, the page gets a text that says so. With PEAS, VCStage cannot see each refusal (ADR 0021). VCStage never asks again by itself (ADR 0008).

## Considered options

- **Classmates and phones can also send 圖片.** Rejected: each person on the same network could then use the account or the 課堂金鑰 of the student. It also reverses ADR 0007.
- **Keep each 圖片 in the project.** Rejected: a photo of homework can have a name on it, and the project goes into git.
- **A reminder on each page, or before each question.** Rejected: the chat has none, and the stage has only what the student wants.
- **Send the first 3 圖片 and leave out the others.** Rejected: the page has no place where VCStage can say it, so the student would think that the agent saw all of them.
- **Delete the Session also when a 圖片 stays on the platform,** as in the chat. Rejected: there the student gets a message when VCStage knows that a 圖片 can stay. Here nobody would know it, and VCStage could not find the 圖片 again.

## Consequences

- The limit of the newest 10 圖片 has no effect here, because each 網頁提問 has its own Session.
- A `page-` Session with its 圖片 can stay on the platform until a later login. With a 名單, the cleanup looks only at the agents in it and at the 聊天對象 (`docs/design/page-question.md`, section 3.3). So when an agent is in neither place, its 圖片 can stay.
- Automated tests cover a 網頁提問 with 圖片, with a fake platform and a fake router. On 2026-12-28, we also tested it with the real Agent Builder and with the real PEAS program, each with a real model. Each answer used the 圖片, and VCStage deleted the 圖片 after the 網頁提問. On the same day, we tested it one time with a real camera, with PEAS. We have not tested it with a model that cannot see images.
