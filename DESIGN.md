# Design

The WebTheory Command Center dashboard (static/). Customer websites are designed one by one by the Design Agent with Impeccable and are not covered here.

## Mode

Operate. Dylan runs his agency from it all day on a MacBook, in daylight. Precision and calm beat expression. The one exception is the Agents tab's neural workspace, a deliberate futuristic moment (animated "strings of memory").

## Color

Restrained: cool neutral grounds tinted slightly blue, ink text, one accent.

| Token | Value | Use |
|---|---|---|
| `--bg` | #f5f7fb | page |
| `--surface` | #ffffff | panels |
| `--ink` / `--ink-2` | #0f172a / #334155 | text |
| `--muted` | #5b6678 | secondary text (AA on white and on `--bg`) |
| `--faint` | #6b7280 | tertiary text, still AA |
| `--indigo` (accent) | #2848c8 cobalt | primary actions, links, focus, selection. The name is historical. |
| status | good #15803d, warn #b45309, info #2848c8, idle #4b5563, bad #dc2626 | always paired with a word, never color alone |
| stages | discovered #3b82f6, qualified #f59e0b, demo #a855f7, contacted #ef4444, converted #22c55e | map dots, badges, sales lanes (lane tint + dot, no edge bars) |

No purple-to-cyan gradients, no colored glows.

## Type

- Headings: Bricolage Grotesque, self-hosted in static/fonts (variable, 500 to 800).
- Everything else: the Mac's system font (-apple-system / SF Pro). It is a workhorse UI face and needs no download.
- Numbers in tables and counters use tabular figures. Headings use `text-wrap: balance`.

## Shape and depth

Radius 18px for panels, 12px for controls. Shadows are soft, offset and neutral (`--shadow`, `--shadow-lg`).

## Motion

Short transitions on hover and state changes. No decorative pulsing, blinking or looping shine. The only continuous motion is the neural workspace and the "agent is typing" dots, which reflect real waiting.

## Voice

Plain words for a beginner. Buttons say what will happen ("Open in Gmail", "Find leads in this area").

## Known gaps (Impeccable advisories kept on purpose for now)

- Emoji are still used as small icons in buttons and stat cards. Replacing them with one drawn icon set is the next design pass.
- Agent identity colors in the neural workspace include violet.
