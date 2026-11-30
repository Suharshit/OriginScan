# OriginScan dashboard

Web dashboard for the OriginScan PR bot: every reviewed pull request, what was flagged,
who wrote the code (AI or human), how much code was read, plus a plain-language "How it
works" page and the research results.

Next.js 16 on Vercel, data in the `scans` table of the `originscan-hub` Supabase project.
The GitHub Action sends each scan to `POST /api/ingest` (see `docs/bot-setup.md`).

| Page | What |
| --- | --- |
| `/` | Totals, who wrote the changed code, flagged share by origin, recent pull requests |
| `/repos/<owner>/<name>` | Pull requests of one repository |
| `/repos/<owner>/<name>/pull/<n>` | One pull request: verdict per function, L1 → L2 → L3 path, code read vs everything, history |
| `/how` | How OriginScan works, for non-specialists |
| `/research` | Research questions and the pilot table (`data/pilot_table.csv`, copied from `analysis/out/`) |
| `/api/ingest` | Upload endpoint (bearer token) |

## Run locally

```powershell
cd dashboard; npm install
```
```powershell
$env:DASHBOARD_SAMPLE = "1"; npx next dev
```

`DASHBOARD_SAMPLE=1` shows `data/sample_scans.json` with a "sample data" banner and no
database: use it to work offline, or as a fallback in a demo. Without it, copy
`.env.example` to `.env.local` and fill in the keys.

## Deploy on Vercel (once)

1. New project from this GitHub repository, **Root Directory: `dashboard`**.
2. Environment variables:
   - `SUPABASE_URL` = `https://pveabspuwrplaacwcyko.supabase.co`
   - `SUPABASE_SERVICE_KEY` = the project's **secret key** (`sb_secret_…`, Supabase →
     Project Settings → API Keys). A legacy `service_role` key also works. Not the
     publishable key. Server only; the browser never sees it.
   - `INGEST_TOKEN` = a long random string. Put the same value in each scanned
     repository as the secret `ORIGINSCAN_DASHBOARD_TOKEN`.
3. Deploy, then set the Action's `dashboard-url` to the Vercel URL.

The `scans` table has row-level security on and no public policies, so only this
server (service key) can read or write it. Pages are public and read-only.

## Show the pilot results

After the mini grid has run:

```powershell
python analysis/pilot_table.py --grid data/grid/<run_id>.parquet
```
```powershell
Copy-Item analysis/out/pilot_table.csv dashboard/data/pilot_table.csv
```

Commit the CSV; the research page reads it on each request.
