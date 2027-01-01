---
name: TableSleuth
description: An inspection console for Iceberg, Delta and Parquet. Dense, calm and built for scanning.
colors:
  ocean-500: "#1d80c4"
  ocean-600: "#1868a0"
  ocean-700: "#14527e"
  seafoam-500: "#22a87a"
  ember-500: "#e08a3c"
  canvas-light: "#f5f7f9"
  canvas-dark: "#0a0f15"
  surface-light: "#ffffff"
  surface-dark: "#121922"
  border-light: "#d3dae1"
  border-dark: "#303c49"
typography:
  title:
    fontFamily: "ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 600
  body:
    fontFamily: "ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
  label:
    fontFamily: "ui-sans-serif, system-ui, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 500
rounded:
  sm: "0.25rem"
  md: "0.5rem"
---

# Design System: TableSleuth

## Overview

TableSleuth is Jidou's sibling and shares its palette and console feel. Every screen answers a
question about a table, so numbers and states come first and decoration is left out.

All colors are defined in `frontend/src/index.css`. The gray scale replaces Tailwind's, so ordinary
`gray-*` classes already use it. The three accents are used as `bg-[var(--color-ocean-600)]`, for a
reason explained in that file.

## Colors

Each accent has one meaning:

| Accent | Meaning | Used for |
|---|---|---|
| **Ocean** (blue) | Primary, in progress | Main buttons, focus rings, running tasks |
| **Seafoam** (green) | Good, done | Completed tasks, connected services, resolved findings |
| **Ember** (orange) | Needs attention | Failed tasks, unreachable services |
| Gray | Neutral | Waiting or cancelled tasks, secondary text |

- A badge has a pale background with dark text of the same color, and the reverse in dark mode.
- Findings have a color for each level: high is strong ember, medium is sand (yellow), low is gray. Sand is
  used for nothing else.
- Color never carries meaning alone. A state always has a word beside it.
- Jidou uses red for failed tasks and two kinds of focus ring. TableSleuth does not.

## Typography

System fonts only.

- **Title:** 20px, semibold. One per page. The numbers at the top of the dashboard have this size too.
- **Section heading:** 14px, medium.
- **Body:** 14px.
- **Label:** 12px, for badges, times and notes.

Numbers that are compared or that change use `tabular-nums`. Logs, paths and SQL use the monospace
font.

## Layout

- One centered column, at most `max-w-6xl` wide, below a top bar. No sidebar.
- The top bar is dark in both themes and stays in view.
- Built for a computer screen. A narrow window must still work, without scrolling sideways.
- Selected snapshots, tabs and filters go in the address, so a view can be bookmarked.

## Shapes and Depth

- 4px corners on controls and badges, 8px on cards. Progress bars and status dots are fully round.
- Cards have one small shadow. Nothing else does.

## Components

- **Button** (`ui/Button`): `primary` for the one main action on a page, `quiet` for actions on a row.
- **Card** (`.card`): the surface for a list item or a section.
- **Badge**: a state in one word.
- **Dot** (`ui/Dot`): whether a connection or service works. The text next to it says the same.
- **Progress bar**: always comes with a `<progress>` element for screen readers.
- **Focus**: every control shows the same ocean ring when reached by keyboard. It is set once, in
  `index.css`. When a question or form closes, the focus returns to the button that opened it
  (`useReturnFocus`).
- **Foldout** (`ui/Foldout`): a row that opens when it is clicked, for earlier results that would make a page
  long. The closed row already says what matters. It can have a link at its end, next to the summary and not in it.
- **Version heading** (`VersionHead`): says which version a tab shows, and lets the user choose another.
- **Pages** (`ui/Pages`): leads through a long list. The number of the page is in the address.
- **Sortable heading** (`ui/SortHead`): sorts a table by its column. Numbers start with the largest, and
  unknown values always come last.
- **PageHeading**: the one title of a page. It also names the browser's tab.
- **Link**: underlined inside a paragraph, where only the color would tell it from the text.

New shared components go in `components/ui/`, starting from Jidou's version when it has one.

## Words

- Sentence case. A button names its action: "Run a test task", not "Submit".
- An error says what happened and, if known, what to do.
- Loading, empty and failed are three different states, and each has its own text.

## Don't

- Add gradients, illustrations, large display type or animation for its own sake.
- Add a fourth accent, or use an accent for decoration.
- Show an estimate as if it were measured.
