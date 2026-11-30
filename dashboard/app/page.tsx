import Link from "next/link";
import { Bar, Kpi, OriginBadge, ResultBadge } from "@/components/Badges";
import { allScans, configured, latestPerPr } from "@/lib/db";
import { ago, n, pct, savedShare } from "@/lib/format";

export const dynamic = "force-dynamic";

export default async function Overview() {
  const scans = latestPerPr(await allScans());
  const funcs = scans.flatMap((s) => s.summary.functions);
  const ai = funcs.filter((f) => f.origin === "ai");
  const human = funcs.filter((f) => f.origin === "human");
  const unknown = funcs.length - ai.length - human.length;
  const vuln = funcs.filter((f) => f.vulnerable).length;
  const used = scans.reduce((a, s) => a + s.summary.context_tokens, 0);
  const base = scans.length && scans.every((s) => s.summary.l3_baseline_tokens)
    ? scans.reduce((a, s) => a + (s.summary.l3_baseline_tokens || 0), 0)
    : null;
  const saved = savedShare(used, base);
  const repos = new Set(scans.map((s) => s.repo)).size;

  return (
    <>
      <section className="hero">
        <h1>Trace every change<br />to its origin.</h1>
        <p>
          Security review for pull requests. It tells AI-written code from human code, checks each
          changed function, and reads more of the codebase only when it is unsure.{" "}
          <Link href="/how">How it works</Link>
        </p>
      </section>

      {!configured() && (
        <p className="alert" style={{ marginTop: 16 }}>No database configured yet (SUPABASE_URL, SUPABASE_SERVICE_KEY).</p>
      )}

      <div className="grid g4" style={{ marginTop: 24 }}>
        <Kpi value={n(scans.length)} label={`Pull requests · ${repos} repo${repos === 1 ? "" : "s"}`} />
        <Kpi value={n(funcs.length)} label="Functions checked" />
        <Kpi value={n(vuln)} label="Critical findings" />
        <Kpi value={saved === null ? "–" : pct(saved)} label="Less code read than a full check" />
      </div>

      <div className="grid g2" style={{ marginTop: 12 }}>
        <div className="panel">
          <div className="label">Origin of the changed code</div>
          {([["ai", ai.length], ["human", human.length], ["unknown", unknown]] as const).map(([o, c]) => (
            <div key={o}>
              <div className="row"><OriginBadge origin={o} /><span className="mono">{n(c)}</span></div>
              <Bar share={funcs.length ? c / funcs.length : 0} tone={o === "ai" ? undefined : "muted"} />
            </div>
          ))}
          <p className="small muted" style={{ margin: "12px 0 0" }}>
            From commit trailers such as <code>Co-authored-by: Copilot</code> and known AI bot accounts.
          </p>
        </div>
        <div className="panel">
          <div className="label">Critical findings by origin</div>
          {([["ai", ai], ["human", human]] as const).map(([o, list]) => {
            const v = list.filter((f) => f.vulnerable).length;
            return (
              <div key={o}>
                <div className="row"><OriginBadge origin={o} /><span className="mono">{v} / {list.length}</span></div>
                <Bar share={list.length ? v / list.length : 0} tone="bad" />
              </div>
            );
          })}
          <p className="small muted" style={{ margin: "12px 0 0" }}>Share of checked functions flagged as vulnerable.</p>
        </div>
      </div>

      <h2>Recent pull requests</h2>
      {scans.length === 0 ? (
        <div className="panel empty">
          <p><b>No pull requests reviewed yet.</b></p>
          <p className="small muted">Add the OriginScan GitHub Action to a repository (<code>docs/bot-setup.md</code>). Results appear here after its first pull request.</p>
        </div>
      ) : (
        <div className="panel table-wrap" style={{ padding: 0 }}>
          <table>
            <thead>
              <tr><th>Pull request</th><th>Repository</th><th>Result</th><th>Origin</th><th>Reviewed</th></tr>
            </thead>
            <tbody>
              {scans.map((s) => (
                <tr key={s.id}>
                  <td>
                    <Link href={`/repos/${s.repo}/pull/${s.pr_number}`}>
                      <span className="mono">#{s.pr_number}</span> {s.pr_title || "(no title)"}
                    </Link>
                    {s.author && <div className="small muted">by {s.author}</div>}
                  </td>
                  <td><Link href={`/repos/${s.repo}`} className="mono small">{s.repo}</Link></td>
                  <td><ResultBadge vulnerable={s.summary.vulnerable > 0} count={s.summary.vulnerable || undefined} /></td>
                  <td>
                    <span style={{ display: "inline-flex", gap: 6, flexWrap: "wrap" }}>
                      {s.summary.ai > 0 && <span><OriginBadge origin="ai" /> <span className="mono small">{s.summary.ai}</span></span>}
                      {s.summary.human > 0 && <span><OriginBadge origin="human" /> <span className="mono small">{s.summary.human}</span></span>}
                      {s.summary.ai + s.summary.human === 0 && <OriginBadge origin="unknown" />}
                    </span>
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
