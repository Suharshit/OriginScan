import { readFileSync } from "node:fs";
import path from "node:path";
import type { IngestPayload, ScanRow } from "./types";

/** DASHBOARD_SAMPLE=1: read data/sample_scans.json instead of Supabase (offline demo). */
export const SAMPLE = process.env.DASHBOARD_SAMPLE === "1";

function sampleScans(): ScanRow[] {
  const file = path.join(process.cwd(), "data", "sample_scans.json");
  return JSON.parse(readFileSync(file, "utf-8")) as ScanRow[];
}

const URL = (process.env.SUPABASE_URL || "").replace(/\/$/, "");
const KEY = process.env.SUPABASE_SERVICE_KEY || "";

export function configured(): boolean {
  return SAMPLE || Boolean(URL && KEY);
}

async function rest(path: string, init: RequestInit = {}): Promise<Response> {
  const res = await fetch(`${URL}/rest/v1/${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      apikey: KEY,
      // Legacy service_role keys are JWTs and also go in Authorization. New secret keys
      // (sb_secret_...) are not JWTs: Supabase reads them from the apikey header only.
      ...(KEY.startsWith("eyJ") ? { Authorization: `Bearer ${KEY}` } : {}),
      "Content-Type": "application/json",
      ...(init.headers || {}),
    },
  });
  if (!res.ok) throw new Error(`Supabase ${res.status}: ${await res.text()}`);
  return res;
}

const LIST = "id,repo,pr_number,head_sha,pr_title,pr_url,author,summary,created_at,report->detector";

/** Every scan, newest first (summary only, no full report). */
export async function allScans(limit = 500): Promise<ScanRow[]> {
  if (SAMPLE) return sampleScans().slice(0, limit);
  if (!configured()) return [];
  const res = await rest(`scans?select=${LIST}&order=created_at.desc&limit=${limit}`);
  const rows = (await res.json()) as (ScanRow & { detector?: ScanRow["report"] })[];
  return rows.map((r) => ({ ...r, report: { detector: (r as { detector?: never }).detector } }));
}

/** The newest scan of each pull request. */
export function latestPerPr(scans: ScanRow[]): ScanRow[] {
  const seen = new Set<string>();
  return scans.filter((s) => {
    const key = `${s.repo}#${s.pr_number}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** All scans of one pull request, newest first, with the full report. */
export async function prScans(repo: string, pr: number): Promise<ScanRow[]> {
  if (SAMPLE) return sampleScans().filter((s) => s.repo === repo && s.pr_number === pr);
  if (!configured()) return [];
  const q = `scans?select=*&repo=eq.${encodeURIComponent(repo)}&pr_number=eq.${pr}&order=created_at.desc`;
  return (await (await rest(q)).json()) as ScanRow[];
}

export async function upsertScan(p: IngestPayload): Promise<void> {
  if (SAMPLE) throw new Error("sample mode is read-only");
  await rest("scans?on_conflict=repo,pr_number,head_sha", {
    method: "POST",
    headers: { Prefer: "resolution=merge-duplicates,return=minimal" },
    body: JSON.stringify({
      repo: p.repo,
      pr_number: p.pr_number,
      head_sha: p.head_sha,
      pr_title: p.pr_title || null,
      pr_url: p.pr_url || null,
      author: p.author || null,
      summary: p.summary,
      report: p.report,
      created_at: new Date().toISOString(),
    }),
  });
}
