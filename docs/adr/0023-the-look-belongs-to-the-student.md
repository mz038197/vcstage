# The look of VCStage belongs to the student, in `stage/look/`

Status: accepted (VC-733). It amends ADR 0001 and ADR 0011. On 2026-12-28, Vans agreed to the design. Comments on VC-733 record this. The code is in `shell/look.py`, `shell/look_font.py`, `shell/look_logo.py`, `shell/static/js/look.js` and `shell/static/js/look-live.js`. The steps for the Coding Agent are in the skill `choose-style`.

A student wants to say one sentence, such as 「主色換成藍色」, and see their own look. Before this decision, the logo, the name, the colours, the font and the round corners of the two side columns were in `shell/`. 恢復原本的 takes changes in these files away. The two example pages on the stage had their own copies of the colours, so a new colour in `shell/static/css/style.css` did not reach them. With this decision, one place holds the 外觀, and it belongs to the student.

## The decision

### Where it is

- **The 外觀 is in `stage/look/`:** the name, the logo, the colours, the font, the round corners, and the choice between light and dark. Apart from `db.js`, `agent.js` and `ai.js`, `stage/` already belongs to the student. It is in git, and the pages can read it.
- **One 外觀 is for the whole project:** the menu, the chat, 我的工具, the 確認視窗 and the pages on the stage. When the student changes the main colour, the pages change too. When a page has colours that the student designed for that page, the Coding Agent names the page and asks first. When the student keeps them, the Coding Agent writes an exception and does not ask again.
- **Without `stage/look/`, VCStage looks as before.** So an update does not change how an old project looks.
- **When something in the 外觀 is wrong, VCStage says what is wrong, and the app still opens:**
  - When VCStage cannot read the settings file `look.json`, it uses the original look.
  - When the choice between light and dark, a colour, a font or the round corners are wrong, all of these are the original ones. The name and the logo stay.
  - When only the name or the logo is wrong, VCStage does not use that one. The rest stays.

### What the student can change

- **The name and the logo of the student take the place of the ones of VCStage** at the top of the menu, in the tab icon and in the tab title. A logo is a PNG, JPG, WebP or SVG file. With both, the menu shows the logo and the name. Without a logo, the menu shows the name as text, and the tab icon shows its first character. With only a logo, the tab title still says VCStage.
- **The messages of the program still say VCStage,** for example 「VCStage 沒有回答」. So the teacher and the Coding Agent know which program has the problem.
- **Each 外觀 has colours for light and for dark.** The student chooses one time, and the Coding Agent makes both. The student can also keep the project always light or always dark.
- **The important text stays easy to read.** VCStage chooses white or black text for the filled buttons. For example, a button in light yellow gets black text. The Coding Agent checks the text, the secondary text and the main colour with a small program. When a colour that is hard to read is not part of the change, it tells the student and asks if it should change the colour.
- **The colours of the lights, the errors and the warnings do not change,** because they have a meaning.
- **The round corners have three steps:** square, a little round and very round. In the settings they are the numbers 0, 1 and 2. A number between them also works, for a student who wants only a little more. Circles stay circles.
- **A Chinese font comes from the computer.** The project holds no Chinese font file, because it is very large. A computer without that font uses a default font. A font file for English can be in the project. The 外觀 loads no font from another site, and `DESIGN.md` has the same rule for the pages.

### Update and restore

- **更新 VCStage and 恢復原本的 do not change `stage/look/`.** Colours that the student changed directly in `shell/` still follow the rules of ADR 0011: 恢復原本的 takes them away.
- **「外觀換回原本的」 is a request of its own.** It changes only the 外觀, the style in `DESIGN.md` and the CSS of the style in the pages. It does not change the program, apart from an old look in `shell/` (below). The Coding Agent first says what goes away, and waits for the agreement of the student. Then it commits the work of the student, so the old look and the logo can come back.
- **When the student changed the colours in `shell/` before,** the Coding Agent moves the colours that `look.json` can hold to `stage/look/` at the first change of the 外觀. It tells the student which ones stay in `shell/`. The colours of the two side columns stay the same after the move, apart from button text that was hard to read. The Coding Agent first says what looks different. When the first request is 「外觀換回原本的」, the Coding Agent names these colours too, and puts the original ones back in `shell/` after the student agrees.

### `DESIGN.md`

- **A project has at most one `DESIGN.md`, and it belongs to the student.** A new project starts with one. It holds the style and the rules in words. It does not repeat the values of the colours. The ones that the student chose are in `stage/look/`, and the original ones are in `shell/`.
- **An update adds `DESIGN.md` only when the project has none** (ADR 0011).

### Who does it

- **Only the Coding Agent changes the 外觀.** A Remote Agent or a PEAS agent asks the student to say the same sentence to the Coding Agent.
- **A new skill, `choose-style`, helps the student to choose a style.** The student chooses one of our styles, gives the address of a website, or gives a screenshot when the website needs a login or the Coding Agent cannot open it. From a website, the Coding Agent takes only the colours, the kind of font, the round corners and the spacing. It does not take the logo, the images or the text.
- **When the student asks for help to choose, or gives a website, they see three samples with the content of their own page,** one at a time. When the student names one of our styles, there are no samples. A click in a sample does not change the data. After the choice, the Coding Agent puts the style into the project and deletes all samples. When the student chooses none, it also deletes all samples, and the project stays as it was.
- **The content comes first.** When the first page is ready and the project has no 外觀 yet, the Coding Agent asks one time if the student wants to choose a style. The student can say no.

## Considered options

- **Keep the look in `shell/`.** Rejected: 恢復原本的 takes it away, and an update can ask the student about it.
- **Change only the side columns, and leave the pages.** Rejected by Vans on 2026-12-28: the whole project has one style.
- **恢復原本的 also restores the look.** Rejected by Vans on 2026-12-28: the student would lose the logo and the colours because of an error in the program.
- **Put a small line 「用 VCStage 製作」 in the menu, or put the name of the student also in the messages.** Rejected: the work belongs to the student, but an error message must name the program.
- **Give the students one of the large public design tools.** Rejected: a small skill with the same basic rules is enough.

## Consequences

- 我的工具 and the 確認視窗 have ports of their own (ADR 0009 and ADR 0010). So the 外觀 must reach these ports too.
- A page gets the colours, the fonts and the round corners of the 外觀 only when it reads them from `/static/look.css`. The choice between light and dark is different: when the student keeps the project always light or always dark, a page on the stage with its own colours for light and for dark follows this too, because the browser tells the page the choice of VCStage. The Coding Agent changes the old pages at the first change of the colours, the font, the round corners or the choice between light and dark. A new name or a new logo alone changes no page.
- Classmates who open the stage with `--host` can also open the files in `stage/look/`.
- Many small buttons of VCStage are less than 44 pixels high. This decision does not change them. `DESIGN.md` names them as an exception to its rule for buttons.
- The text on the screen, the layout, the form of the chat and the parts that a student can hide are not in this decision. Vans decides about them after the first part.
