import { timingSafeEqual } from "node:crypto";
import { configured, upsertScan } from "@/lib/db";
import type { IngestPayload } from "@/lib/types";

export const dynamic = "force-dynamic";

function authorised(header: string | null): boolean {
  const token = process.env.INGEST_TOKEN || "";
  if (!token || !header?.startsWith("Bearer ")) return false;
  const a = Buffer.from(header.slice(7));
  const b = Buffer.from(token);
  return a.length === b.length && timingSafeEqual(a, b);
}

const REPO = /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/;
const SHA = /^[0-9a-f]{7,40}$/;

export async function POST(req: Request) {
  if (!authorised(req.headers.get("authorization"))) {
    return Response.json({ error: "unauthorised" }, { status: 401 });
  }
  if (!configured()) {
    return Response.json({ error: "dashboard has no database configured" }, { status: 503 });
  }
  let p: IngestPayload;
  try {
    p = (await req.json()) as IngestPayload;
  } catch {
    return Response.json({ error: "body is not JSON" }, { status: 400 });
  }
  if (!REPO.test(p.repo || "") || !Number.isInteger(p.pr_number) || p.pr_number < 1
      || !SHA.test(p.head_sha || "") || !p.summary || !Array.isArray(p.summary.functions)
      || !p.report) {
    return Response.json({ error: "missing or bad fields" }, { status: 400 });
  }
  await upsertScan(p);
  const base = new URL(req.url).origin;
  return Response.json({ url: `${base}/repos/${p.repo}/pull/${p.pr_number}` });
}
