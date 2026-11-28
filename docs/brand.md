# Brand

How Dexraflow looks, in the README, the generated images and the terminal. This is a
summary of the brand identity folder kept by the team. Where this page and that folder
disagree, the folder wins.

## The files in this repository

`docs/brand/` holds only what the repository uses, copied as supplied:

- `tokens.css`: the colours, type, spacing and radii.
- `logos/`: the lockup (and its reversed version for dark grounds), the mark (and reversed and
  one-colour versions), the wordmark and the app icon.
- `patterns/`: `plane-diagram.svg`, `plane-diagram-dark.svg` and `dot-grid-tile.svg`.
- `fonts/`: Instrument Sans (400, 500, 600) and JetBrains Mono (400, 500), with their licences.
  Both are open fonts under the SIL Open Font License 1.1 (`InstrumentSans-OFL.txt`,
  `JetBrainsMono-OFL.txt`).

Use the logo files exactly as they are. Never redraw, recolour or retype them.

## The idea

- **The plane.** One straight, solid bar in the brand teal, above everything else.
- **The flows.** Thin straight lines from the plane to the tools. Right angles only, never
  curves.
- **The signal.** One amber dot marks the one thing that is moving or needs attention now.
  One per view: if everything glows, nothing does.

## Rules

- No gradients, glows, shadows (except on things that float), pills (except status dots and the
  signal), emoji or 3D.
- No all caps, except small eyebrow labels in the mono face.
- Always spelled **Dexraflow**. Never DexraFlow, Dexra Flow or DEXRAFLOW.
- Sentence case for headings.
- Instrument Sans for anything human; JetBrains Mono for anything machine: commands, field
  names, ids, timestamps and category labels in diagrams.
- Amber is a mark, never text on a light ground. Status colours (success, warning, danger)
  always come with a word and an icon, never colour alone.
- Tiles use the medium radius (8px); the plane bar and badges the small one (4px).
- Diagrams name tools with plain category labels, never vendor logos unless the page is about
  that integration.

## In the terminal

The terminal uses the same tokens (`dexraflow/theme.py`): the dark theme by default, since most
terminals are dark, and the light theme with `DEXRAFLOW_THEME=light`.

- The banner is the plane: one straight teal bar across the terminal, then the logo mark drawn
  small from the logo file itself, beside the name "Dexraflow", the version and the tagline.
  Under 80 columns it is one line. It is left out with `NO_COLOR`, `--plain`, `--no-banner`, or
  when the output is not a terminal.
- One amber signal per screen: the node of the logo mark, or the dot before the name on the
  one-line banner. Amber is never used for words.
- Success, warning and danger are always a word with an icon beside it (✔, ▲, ✘), never colour
  alone. A terminal with only 16 colours gets the nearest standard colours.

Contrast of every text colour on its theme's surface (`#0c1315` dark, `#f5f7f6` light). A test
fails if any drops under 4.5:1.

| Theme | Token | Colour | Contrast |
|---|---|---|---|
| dark | `ink` | `#e6eeec` | 15.90:1 |
| dark | `ink-muted` | `#95a7a3` | 7.44:1 |
| dark | `brand` | `#3bbfaf` | 8.27:1 |
| dark | `success` | `#4cc48a` | 8.55:1 |
| dark | `warning` | `#f0a04b` | 8.78:1 |
| dark | `danger` | `#f2766d` | 6.78:1 |
| light | `ink` | `#0f1a1f` | 16.43:1 |
| light | `ink-muted` | `#4f5e5b` | 6.33:1 |
| light | `brand` | `#0b6e69` | 5.66:1 |
| light | `success` | `#1e7a4a` | 4.96:1 |
| light | `warning` | `#9a5b00` | 5.04:1 |
| light | `danger` | `#b8322b` | 5.53:1 |

The "/" command list adds three pairs: rows in `ink` and fixes in `ink-muted` on
`surface-raised`, and the selected row in `on-brand` on `brand`. The same test checks them.

| Theme | Pair | Contrast |
|---|---|---|
| dark | `ink` on `surface-raised` | 14.54:1 |
| dark | `ink-muted` on `surface-raised` | 6.81:1 |
| dark | `on-brand` on `brand` | 7.53:1 |
| light | `ink` on `surface-raised` | 17.68:1 |
| light | `ink-muted` on `surface-raised` | 6.81:1 |
| light | `on-brand` on `brand` | 6.09:1 |

## Voice

Calm and specific, like a RevOps lead who has fixed your stack before. Say what happened,
where, and what to do next. Name tools and fields exactly as people see them. Never
alarmist: no exclamation marks, no "CRITICAL".

## The licence and the name

The Dexraflow code is open source under the MIT licence. The licence covers the code, not the name or logo. Please don't use the Dexraflow name or logo in a way that suggests your project or product is the official one. Forks and projects built on Dexraflow can say so plainly, for example "built on Dexraflow".

The code is MIT licensed. The Dexraflow name and logo are not covered by that licence: you may use them
to refer to this project, but not to suggest that a fork is the official one.
