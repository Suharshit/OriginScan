# Demo script (Dec 5 rehearsal, mid-term viva)

Five minutes, three parts: the tool on a real pull request, the first numbers, what comes
next. Everything shown already exists and was checked on 2026-11-30.

| Thing | Where |
| --- | --- |
| Demo repo (`tinykv`, a small C config parser) | https://github.com/Suharshit/OriginScanDemo |
| Demo pull request | https://github.com/Suharshit/OriginScanDemo/pull/1 |
| Workflow that runs the bot | `.github/workflows/originscan.yml` in the demo repo |
| Dashboard page for the PR | https://originscan-dashboard.vercel.app/repos/Suharshit/OriginScanDemo/pull/1 |
| Pilot table | `analysis/out/pilot_table.md` (run `mini-20261130`; see `docs/decisions.md`) |

## Before the talk (the day before and 30 minutes before)

1. Open the four links above in browser tabs, in that order, logged in to GitHub.
2. Check the PR comment is there and the dashboard page loads. If the comment is
   missing, re-run the last workflow run (Actions tab → *Re-run all jobs*); it takes
   about 6 minutes, so never start it during the talk.
3. Have a backup: screenshots of the PR comment (collapsed and expanded) and of the
   dashboard page, plus the recorded video from the rehearsal.
4. Do **not** push to the demo PR on the day: a new push re-runs the bot and replaces
   the comment with a fresh, possibly different result (the detector runs at
   temperature 0.7 on a free model).

## Part 1 · The tool on a pull request (about 2½ minutes)

**Show the PR** (Files changed tab).

> "This is a normal pull request on a small C library. It has two commits. One was
> written with GitHub Copilot: you can see the `Co-authored-by: Copilot` line in the
> commit message. The other was written by a person."

- Commit 1 adds `kv_unescape` (AI-assisted). It copies into a 128-byte stack buffer
  `tmp` with no bounds check, so a long value overflows it (CWE-120/121). This bug is
  deliberate.
- Commit 2 changes `kv_trim` (human).

**Show the bot's comment** (Conversation tab).

> "On every pull request our GitHub Action runs OriginScan. It finds the C functions
> the PR changed, works out who wrote each one from the commit history, and asks an
> LLM detector whether each is vulnerable, three times."

Point at the table, column by column:

- **Written by:** 🤖 AI for `kv_unescape` (from the Copilot trailer), 👤 Human for
  `kv_trim`.
- **Code read:** L1 is the function alone, L2 the whole file, L3 the connected code
  (callers and callees). The bot starts small and reads more only when the three runs
  disagree. This is the research question: how much context is worth paying for, and
  should AI-written code be treated differently?
- **Result / Confidence:** `kv_unescape` is flagged CRITICAL, CWE-120, with a link to
  line 87 (`tmp[i++]`, the unchecked write). Confidence is how many of the three runs
  agree: here 3/3, already at L1.

**Expand "Why these results"**: the escalation trail, step by step. This is the core
idea of the project, so slow down here.

> "Look at `kv_trim`, the human function. Reading the function alone (L1), the three
> runs split 2 to 1: it could be dereferencing a NULL pointer. Reading the whole file
> (L2) did not settle it. So the bot read the connected code (L3): the two places that
> call `kv_trim`. They only ever pass it a valid buffer, and with that context all three
> runs agree it is safe. The AI-written `kv_unescape` needed none of that: the overflow
> is visible in the function itself, so it stopped at L1."

> "That is the trade-off we study: more context costs tokens, so the bot only pays for
> it when it is unsure, and the paper measures when it is worth it and whether
> AI-written code needs a different starting level."

The comment as posted on 2026-11-30 (run of 16:33 UTC): `kv_trim` 👤 Human,
L1 → L2 → L3, Clear, 3/3; `kv_unescape` 🤖 AI, L1, CRITICAL CWE-120 line 87, 3/3.
If the comment on the day differs, describe what it shows; the backup screenshots are
of this version.

**Click the dashboard link**: the same result, kept per repository and PR.

## Part 2 · First numbers (about 1½ minutes)

Show the pilot table. Say exactly this much and no more:

> "We pre-registered the study and froze it with a git tag before running anything
> real. Then we ran a first mini grid: 10 dev slots from SecRepoBench, each with the
> vulnerable version before the fix and the safe version after it, at three context
> levels, three runs each: 180 calls on a self-hosted 14B model, all 180 completed."

> "The honest result: this small model almost always answers 'safe' (157 of 180
> calls), so it does not yet separate the vulnerable from the fixed versions, and more
> context did not change that. It is 10 slots, so every number moves by 10 points per
> version. What this run proves is that the pipeline works end to end, from benchmark
> to results table, with full provenance."

## Part 3 · What comes next (about 1 minute)

- Full dev grid, then tune the escalation threshold and the origin-aware start levels
  on dev only; test split untouched until those are committed.
- AI-written versions of the same slots (two generator models) so the AI vs human
  comparison has data.
- The stronger detector on the grid, and the static-tool baseline (Cppcheck,
  Flawfinder).

## Likely questions

- **"The human function was flagged too / not flagged."** Results vary between runs:
  three runs at temperature 0.7 on a free hosted model. Before the L3 fix of
  2026-11-30, `kv_trim` was sometimes flagged for a missing NULL check, because L3 did
  not yet add its callers; with the callers in view it came out clear 3/3. That is why
  confidence is shown, and why the bot reads more code when the runs disagree.
- **"Why only 2/3 (or 1/3) runs agree?"** Either the runs disagreed, or a call to the
  free model failed or gave a reply that could not be read; a failed run counts as not
  agreeing, and a tie is flagged for review rather than dropped. Each failed run is
  logged in the Action log with its reason.
- **"Did it really read more code at L2 and L3?"** Only when there is more to read. L2
  adds the same-file types, macros and helpers the function uses; L3 adds its callers
  and callees. `kv_trim` gains its two callers at L3; `kv_unescape` is new and nothing
  calls it yet, so every level shows the function alone.
- **"How does it know the code is AI-written?"** Commit trailers and known agent
  co-authors and bot authors (Copilot, Claude, Cursor, Devin, … in `config/agents.yaml`).
  AI code committed without any trailer looks human, and squash merges that strip
  trailers give "unknown"; both are known limits (`docs/limitations.md`).
- **"Which model?"** The PR bot uses `nvidia/nemotron-3-ultra-550b-a55b:free` on
  OpenRouter. The mini grid used `Qwen2.5-Coder-14B-Instruct-AWQ` on Kaggle (2× T4,
  vLLM), $0.
- **"Is the 50% accuracy good?"** No. It equals answering "safe" every time. That is a
  finding about this model and prompt on 10 slots, not about the method.


## Backup plan: if the network or GitHub fails

Everything below runs locally with no network and no API key. Do it once before the talk
so the folder is already cloned.

Setup (before the talk, with the OriginScan venv active):

```powershell
cd E:\OriginScanDemo
git fetch origin pull/1/head:pr1
git switch pr1
```

Run during the talk (about 30 seconds):

```powershell
originscan scan --repo . --diff origin/main...HEAD --detector fake --out out
```

Expected output:

```
Found 2 affected function(s).
  kv_trim (src/kv.c): origin=human, start=L1
  kv_unescape (src/kv.c): origin=ai, start=L1
Scan complete: 2 functions, 1 finding(s), 304 tokens used.
```

What to say:

> "No network, so I'm running the same scan locally. It finds the two changed functions
> and works out who wrote each one from the commit history: `kv_unescape` is AI, from the
> Copilot trailer, and `kv_trim` is human. This offline run uses a fake detector, so its
> verdicts are placeholders. The real verdicts are in the screenshots."

Then show the screenshots of the PR comment and the dashboard page.