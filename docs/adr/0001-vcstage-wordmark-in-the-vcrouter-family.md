# The product is VCStage, with a screen wordmark in the VCRouter family

Status: accepted. ADR 0023 amends it: this wordmark is the default. When the student gives the project a name or a logo, these take its place in the menu, the tab icon and the tab title.

The product shows the name VCStage. The repository, the folder and the Python project are `vcstage`. The wordmark follows the VCRouter one (vans_coding_router ADRs 0084 and 0085) and the VCQuiz one (vans_quizzes_system ADR 0012). A pixel glyph takes the place of the letter V, then the text "CStage" follows. The letters have one colour, and one hollow shape has the accent colour. So a Student who comes from the router or from the quizzes sees the same family, and can tell the three services apart.

## The glyph

The glyph is a V on a 12 x 14 grid, with the 14-row cap height at 0.72em, as tall as the C. Its bottom is on the baseline.

- The two arms are 3 columns wide, as in the VCRouter wordmark. They go down from the top corners for 7 rows and meet in the middle.
- Under the arms is a hollow screen in the brand green `#10b981`: 10 columns by 7 rows, with a 2-pixel edge. The screen is the stage, the middle column of the page, where the agent shows its work.
- The glyph can also look like a television with an antenna. That is accepted: it is still a screen.

The VCRouter node and the VCQuiz node are a small 4 x 4 square. The VCStage screen is larger, so the glyph is easy to tell apart from the other two.

## Where it shows

This is the default, for a project without a name or a logo of the student (ADR 0023).

- The top of the left menu shows the still wordmark at 20px. There is no line of text under it.
- The favicon (`shell/static/favicon.svg`) has the same glyph on a white tile. The border of the tile is the green mixed with 45% black, `#096647`.
- The tab title is the page name, then "· VCStage".
- The colour of the letters is the text colour of the theme, so the wordmark works on the light theme and on the dark theme. The screen is green on both.
- The font is Segoe UI Bold, the same font stack as the other two wordmarks (`--wordmark`).

## Not in this decision

- **No animation.** VCRouter and VCQuiz animate the glyph only on their sign-in page. VCStage has no sign-in page, so the glyph does not move.
- **The page accent follows the logo, when the student has not chosen another colour (ADR 0023).** At first, only the wordmark used the green, and the buttons and the links were purple. Now the accent `--accent` is the same green, and white text sits on the darker `--accent-fill` (`#047857`) so that it stays readable.

## Considered options

A throwaway prototype on the branch `prototype/vcstage-logo` (commit `bd4cf1e`) compared four glyphs with `?variant=` and colours with `?accent=`:

- **A, spotlight**: two beams with dithered light meet on a node over a stage floor. It was the clearest picture of a stage. But at 16px the dither turned grey.
- **B, proscenium**: a bar on top makes a triangle that points down. It reads as a "down" sign.
- **C, data stream**: dashed arms flow into the node. It was the nearest to the VCRouter glyph.
- **D, screen**: the Teacher chose this glyph.

The prototype drew the screen 11 columns wide, from column 1 to column 11, so it was half a column to the right of the V. The final glyph makes it 10 columns wide, centred under the V.

## Consequences

- The glyph has two copies: the wordmark in `shell/static/index.html` and the favicon. The favicon cannot read CSS variables. When the shape or the green changes, edit both files.
- Off Windows, Segoe UI is usually missing. The wordmark then uses the platform UI font, and the 0.72em glyph only roughly matches the C.
