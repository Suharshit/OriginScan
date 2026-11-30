import Link from "next/link";
import { OriginBadge, ResultBadge } from "@/components/Badges";
import { allScans, latestPerPr } from "@/lib/db";
import { ago } from "@/lib/format";

export const dynamic = "force-dynamic";

export default async function RepoPage({ params }: { params: Promise<{ owner: string; name: string }> }) {
  const { owner, name } = await params;
  const repo = `${owner}/${name}`;
  const scans = latestPerPr((await allScans()).filter((s) => s.repo === repo));

  return (
    <>
      <p className="label"><Link href="/">Overview</Link> / {repo}</p>
      <h1 className="mono" style={{ fontWeight: 700, letterSpacing: "-0.02em" }}>{repo}</h1>
      <p className="muted small">
        <a href={`https://github.com/${repo}`}>View on GitHub</a> · {scans.length} pull request{scans.length === 1 ? "" : "s"} reviewed
      </p>
      {scans.length === 0 ? (
        <div className="panel empty"><p>No reviews for this repository yet.</p></div>
      ) : (
        <div className="panel table-wrap" style={{ padding: 0, marginTop: 16 }}>
          <table>
            <thead><tr><th>Pull request</th><th>Result</th><th>Functions</th><th>Origin</th><th>Reviewed</th></tr></thead>
            <tbody>
              {scans.map((s) => (
                <tr key={s.id}>
                  <td>
                    <Link href={`/repos/${repo}/pull/${s.pr_number}`}>
                      <span className="mono">#{s.pr_number}</span> {s.pr_title || "(no title)"}
                    </Link>
                  </td>
                  <td><ResultBadge vulnerable={s.summary.vulnerable > 0} count={s.summary.vulnerable || undefined} /></td>
                  <td className="mono">{s.summary.functions.length}</td>
                  <td>
                    <span style={{ display: "inline-flex", gap: 6, flexWrap: "wrap" }}>
                      {s.summary.ai > 0 && <span><OriginBadge origin="ai" /> <span className="mono small">{s.summary.ai}</span></span>}
                      {s.summary.human > 0 && <span><OriginBadge origin="human" /> <span className="mono small">{s.summary.human}</span></span>}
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
