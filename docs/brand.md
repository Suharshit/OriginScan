# OriginScan brand (from Brand card v1.0)

Used by the dashboard (`dashboard/app/globals.css`, `dashboard/components/Mark.tsx`) and
the PR bot comment. Dark-first: Ink ground, Panel surfaces, Paper text.

## Colour

| Token | Hex | Use |
| --- | --- | --- |
| Signal | `#C8FF3D` | Primary accent, actions, the origin block |
| Ink | `#0B0A0F` | Main ground; text on Signal, Critical and Warning |
| Panel | `#15131B` | Surfaces |
| Paper | `#F4F3F0` | Light ground, text on Ink |
| Critical | `#FF5D5D` | Blocking issues only: a function flagged as vulnerable |
| Warning | `#FFB224` | Needs a look: a step where the runs disagreed |

## Type

- **Geist**: 600 headings, 400 body.
- **JetBrains Mono**: 700 labels (uppercase, wide tracking), 400 code and data.

## The mark (10 × 10 grid)

1. **Frame**: a square O, the area under review.
2. **Scan line**: the pass across the code.
3. **Origin**: the block pulled out of the corner, **where the code came from (AI or a
   person)**.

Clear space: one origin block on every side. Minimum 16 px. Never round, rotate,
outline or add effects. The SVG in `dashboard/components/Mark.tsx` is redrawn from the
card; swap in the official file if there is one.

## Lines, aligned with the project

The card's lines describe tracing a bug back to the commit that caused it. OriginScan's
"origin" is who wrote the code, and it decides how much code to read from that, so the
lines used in the project are:

| Card | Project |
| --- | --- |
| Trace every bug to its origin. | **Trace every change to its origin.** |
| AI code review that reads each pull request, finds what broke, and shows where it started. | **Security review for pull requests. It tells AI-written code from human code, checks each changed function, and reads more of the codebase only when it is unsure.** |
| 03 Origin: the block pulled out of the corner, the source of the issue. | **03 Origin: the block pulled out of the corner, where the code came from.** |
| Tagline: AI code review | **Security review** |
| Example: `ORIGIN → commit a3f9c1e · line 42` | `ORIGIN → AI · Co-authored-by: Copilot · line 13` |

Second line, for the explainer page: **Know who wrote it. Check it accordingly.**

## Voice

Precise. Brief. Evidence first. Name the line, the cause, and where the code came from.
