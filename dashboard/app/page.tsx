import Link from "next/link";
import { Bar, Kpi, OriginBadge, ResultBadge } from "@/components/Badges";
import { allScans, configured, latestPerPr } from "@/lib/db";
import { ago, n, pct, savedShare } from "@/lib/format";

export const dynamic = "force-dynamic";

export default async function Overview() {
  const scans = latestPerPr(await allScans());
  const funcs = scans.flatMap((s) => s.summary.functions);
  const byOrigin = (o: string) => funcs.filter((f) => f.origin === o);
  const ai = byOrigin("ai");
  const human = byOrigin("human");
  const vuln = funcs.filter((f) => f.vulnerable).length;
  const used = scans.reduce((a, s) => a + s.summary.context_tokens, 0);
  const base = scans.every((s) => s.summary.l3_baseline_tokens)
    ? scans.reduce((a, s) => a + (s.summary.l3_baseline_tokens || 0), 0)
    : null;
  const saved = savedShare(used, base);
  const repos = [...new Set(scans.map((s) => s.repo))];

  return (
    <>
      <section className="hero">
        <h1>AI-aware security review for pull requests</h1>
        <p className="muted">
          OriginScan reads every pull request, works out which changed functions were written by AI
          and which by people, and checks each one for security bugs. It reads only a little code
          first and looks further only when it is unsure, so it stays cheap.{" "}
          <Link href="/how">How it works →</Link>
        </p>
      </section>

      {!configured() && (
        <p className="alert">The dashboard has no database configured yet (SUPABASE_URL, SUPABASE_SERVICE_KEY).</p>
      )}

      <div className="grid g4" style={{ marginTop: 16 }}>
        <Kpi value={n(scans.length)} label={`pull requests reviewed in ${repos.length} repositor${repos.length === 1 ? "y" : "ies"}`} />
        <Kpi value={n(funcs.length)} label="changed functions checked" />
        <Kpi value={n(vuln)} label="flagged as vulnerable" />
        <Kpi value={saved === null ? "–" : pct(saved)} label="less code read than checking everything in full" />
      </div>

      <div className="grid g2" style={{ marginTop: 14 }}>
        <div className="panel">
          <h3>Who wrote the changed code</h3>
          <p className="small muted">From commit trailers such as “Co-authored-by: Copilot” and known AI bot accounts.</p>
          {[["🤖 AI-written", ai.length], ["👤 Human-written", human.length],
            ["❔ Unknown", funcs.length - ai.length - human.length]].map(([label, c]) => (
            <div key={label as string} style={{ margin: "8px 0" }}>
              <div className="small" style={{ display: "flex", justifyContent: "space-between" }}>
                <span>{label}</span><span>{n(c as number)}</span>
              </div>
              <Bar share={funcs.length ? (c as number) / funcs.length : 0} />
            </div>
          ))}
        </div>
        <div className="panel">
          <h3>Flagged as vulnerable, by who wrote it</h3>
          <p className="small muted">Share of checked functions the detector flagged.</p>
          {[["🤖 AI-written", ai], ["👤 Human-written", human]].map(([label, list]) => {
            const l = list as typeof funcs;
            const v = l.filter((f) => f.vulnerable).length;
            return (
              <div key={label as string} style={{ margin: "8px 0" }}>
                <div className="small" style={{ display: "flex", justifyContent: "space-between" }}>
                  <span>{label as string}</span><span>{v} of {l.length}</span>
                </div>
                <Bar share={l.length ? v / l.length : 0} tone="bad" />
              </div>
            );
          })}
        </div>
      </div>

      <h2>Recent pull requests</h2>
      {scans.length === 0 ? (
        <div className="panel empty">
          <p><b>No pull requests reviewed yet.</b></p>
          <p className="muted small">Add the OriginScan GitHub Action to a repository (docs/bot-setup.md); results appear here after its first pull request.</p>
        </div>
      ) : (
        <div className="panel table-wrap" style={{ padding: 0 }}>
          <table>
            <thead>
              <tr><th>Pull request</th><th>Repository</th><th>Result</th><th>Written by</th><th>Reviewed</th></tr>
            </thead>
            <tbody>
              {scans.map((s) => (
                <tr key={s.id}>
                  <td>
                    <Link href={`/repos/${s.repo}/pull/${s.pr_number}`}>
                      #{s.pr_number} {s.pr_title || "(no title)"}
                    </Link>
                    {s.author && <div className="small muted">by {s.author}</div>}
                  </td>
                  <td><Link href={`/repos/${s.repo}`}>{s.repo}</Link></td>
                  <td><ResultBadge vulnerable={s.summary.vulnerable > 0} count={s.summary.vulnerable || undefined} /></td>
                  <td className="small">
                    {s.summary.ai > 0 && <><OriginBadge origin="ai" /> {s.summary.ai} </>}
                    {s.summary.human > 0 && <><OriginBadge origin="human" /> {s.summary.human}</>}
                    {s.summary.ai + s.summary.human === 0 && <OriginBadge origin="unknown" />}
                  </td>
                  <td className="small muted">{ago(s.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
