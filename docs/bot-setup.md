# OriginScan PR bot: setup on any repository

The bot is the GitHub Action in `action/`. On every pull request it scans the changed
C/C++ functions, posts **one comment** (updated on each push) and, if configured, sends
the report to the OriginScan dashboard.

## 1. Nothing to set on OriginScan

`Suharshit/OriginScan` is public, so any repository can use
`Suharshit/OriginScan/action@main` directly.

## 2. Add secrets and a variable to the repository being scanned

In that repository: **Settings → Secrets and variables → Actions**. GitHub gives a
workflow only its own repository's secrets, so repeat this in every scanned repository.

| Kind | Name | What |
| --- | --- | --- |
| Secret | `OPENROUTER_API_KEY_BOT` | OpenRouter key for the strong detector (`detector-role: strong`) |
| Secret | `ORIGINSCAN_DASHBOARD_TOKEN` | The dashboard's upload token (`INGEST_TOKEN` on Vercel) |
| Variable | `ORIGINSCAN_DASHBOARD_URL` | `https://originscan-dashboard.vercel.app` |

`GITHUB_TOKEN` is created by GitHub for each run; the workflow's `pull-requests: write`
lets it comment.

## 3. Add the workflow

`.github/workflows/originscan.yml` in the repository being scanned:

```yaml
name: OriginScan
on:
  pull_request:
    types: [opened, synchronize, reopened]

permissions:
  contents: read
  pull-requests: write

jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0          # full history: needed for the diff and for who wrote what

      - uses: Suharshit/OriginScan/action@main
        env:
          OPENROUTER_API_KEY: ${{ secrets.OPENROUTER_API_KEY_BOT }}  # the code reads OPENROUTER_API_KEY
        with:
          detector: llm           # 'fake' = demo mode, no AI model, no key needed
          detector-role: strong   # OpenRouter; 'cheap' needs the Kaggle vLLM server running
          dashboard-url: ${{ vars.ORIGINSCAN_DASHBOARD_URL }}
          dashboard-token: ${{ secrets.ORIGINSCAN_DASHBOARD_TOKEN }}
```

## What the comment shows

- How many changed functions look vulnerable, and how many were written by AI or by a
  person: `Co-authored-by` trailers and authors matched against `config/agents.yaml`
  (Copilot, Claude, Cursor Agent, ...) and GitHub App bots (`name[bot]`).
- One row per function: who wrote it, how much code was read (`L1 → L2 → L3`), the
  result with the CWE and a link to the flagged line, and how many of the k runs agreed.
- Tokens of code read, and how much less that is than reading everything for every
  function.
- "Why these results": the origin evidence and why it read more code.
- A link to the pull request's page in the dashboard.

## Notes

- `detector: fake` runs the whole flow without a model or key (good for a dry run).
- Replies are cached per run, so re-running the same PR does not call the model again.
- The comment is posted before the job's exit code is applied, so it appears even when
  `fail-on-findings: true` fails the check.
