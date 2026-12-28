# The look of VCStage belongs to the student, in `stage/look/`

Status: accepted (VC-733). It amends ADR 0001 and ADR 0011. On 2026-12-28, Vans agreed to the design. Comments on VC-733 record this. The code is not written yet.

A student wants to say one sentence, such as 「主色換成藍色」, and see their own look. Before this decision, the logo, the name, the colours, the font and the round corners of the two side columns were in `shell/`. 恢復原本的 takes changes in these files away. The two example pages on the stage had their own copies of the colours, so a new colour in `shell/static/css/style.css` did not reach them. With this decision, one place holds the 外觀, and it belongs to the student.

## The decision

### Where it is

- **The 外觀 is in `stage/look/`:** the name, the logo, the colours, the font, the round corners, and the choice between light and dark. Apart from `db.js`, `agent.js` and `ai.js`, `stage/` already belongs to the student. It is in git, and the pages can read it.
- **One 外觀 is for the whole project:** the menu, the chat, 我的工具, the 確認視窗 and the pages on the stage. When the student changes the main colour, the pages change too. When a page has colours that the student designed for that page, the Coding Agent names the page and asks first.
- **Without `stage/look/`, VCStage looks as before.** So an update does not change how an old project looks.
- **When VCStage cannot read the 外觀, it uses the original look and says what is wrong.** The app still opens.

### What the student can change

- **The name and the logo of the student take the place of the ones of VCStage** at the top of the menu, in the tab icon and in the tab title. A logo is a PNG, JPG, WebP or SVG file. Without a logo, the menu shows the name as text, and the tab icon shows its first character.
- **The messages of the program still say VCStage,** for example 「VCStage 沒有回答」. So the teacher and the Coding Agent know which program has the problem.
- **Each 外觀 has colours for light and for dark.** The student chooses one time, and the Coding Agent makes both. The student can also keep the project always light or always dark.
- **Text stays easy to read.** For example, a button in light yellow gets dark text.
- **The colours of the lights, the errors and the warnings do not change,** because they have a meaning.
- **The round corners have three steps:** square, a little round and very round. Circles stay circles.
- **A Chinese font comes from the computer.** The project holds no Chinese font file, because it is very large. A computer without that font uses a default font. A font file for English can be in the project. No page loads a font from another site.

### Update and restore

- **更新 VCStage and 恢復原本的 do not change `stage/look/`.** Colours that the student changed directly in `shell/` still follow the rules of ADR 0011: 恢復原本的 takes them away.
- **「外觀換回原本的」 is a request of its own.** It changes only the 外觀 and the style in `DESIGN.md`, and not the program, apart from old colours in `shell/` (below). The Coding Agent first says what goes away, and waits for the agreement of the student. Then it commits the work of the student, so the old look and the logo can come back.
- **When the student changed the colours in `shell/` before,** the Coding Agent moves these colours to `stage/look/` at the first change of the 外觀. The screen looks the same after the move. When the first request is 「外觀換回原本的」, the Coding Agent names these colours too, and puts the original ones back in `shell/` after the student agrees.

### `DESIGN.md`

- **Each project has one `DESIGN.md`, and it belongs to the student.** It holds the style and the rules in words. It does not repeat the values of the colours: these are only in `stage/look/`.
- **An update adds `DESIGN.md` only when the project has none** (ADR 0011).

### Who does it

- **Only the Coding Agent changes the 外觀.** A Remote Agent or a PEAS agent asks the student to say the same sentence to the Coding Agent.
- **A new skill, `choose-style`, helps the student to choose a style.** The student chooses one of our styles, gives the address of a website, or gives a screenshot when the website needs a login. From a website, the Coding Agent takes only the colours, the kind of font, the round corners and the spacing. It does not take the logo, the images or the text.
- **The student sees three samples with the content of their own page,** one at a time. A click in a sample does not change the data. After the choice, the Coding Agent deletes the other samples.
- **The content comes first.** When the first page is ready, the Coding Agent asks one time if the student wants to choose a style. The student can say no.

## Considered options

- **Keep the look in `shell/`.** Rejected: 恢復原本的 takes it away, and an update can ask the student about it.
- **Change only the side columns, and leave the pages.** Rejected by Vans on 2026-12-28: the whole project has one style.
- **恢復原本的 also restores the look.** Rejected by Vans on 2026-12-28: the student would lose the logo and the colours because of an error in the program.
- **Put a small line 「用 VCStage 製作」 in the menu, or put the name of the student also in the messages.** Rejected: the work belongs to the student, but an error message must name the program.
- **Give the students one of the large public design tools.** Rejected: a small skill with the same basic rules is enough.

## Consequences

- 我的工具 and the 確認視窗 have ports of their own (ADR 0009 and ADR 0010). So the 外觀 must reach these ports too.
- A page follows the 外觀 only when it reads it. The Coding Agent changes the old pages at the first change of the 外觀.
- Classmates who open the stage with `--host` can also open the files in `stage/look/`.
- Many small buttons of VCStage are less than 44 pixels high. This decision does not change them. `DESIGN.md` names them as an exception to its rule for buttons.
- The text on the screen, the layout, the form of the chat and the parts that a student can hide are not in this decision. Vans decides about them after the first part.
