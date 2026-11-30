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
      <p className="small"><Link href="/">← Overview</Link></p>
      <h1>{repo}</h1>
      <p className="muted">
        <a href={`https://github.com/${repo}`}>View on GitHub</a> · {scans.length} pull request{scans.length === 1 ? "" : "s"} reviewed
      </p>
      {scans.length === 0 ? (
        <div className="panel empty"><p>No reviews for this repository yet.</p></div>
      ) : (
        <div className="panel table-wrap" style={{ padding: 0, marginTop: 14 }}>
          <table>
            <thead><tr><th>Pull request</th><th>Result</th><th>Functions</th><th>Written by</th><th>Reviewed</th></tr></thead>
            <tbody>
              {scans.map((s) => (
                <tr key={s.id}>
                  <td><Link href={`/repos/${repo}/pull/${s.pr_number}`}>#{s.pr_number} {s.pr_title || "(no title)"}</Link></td>
                  <td><ResultBadge vulnerable={s.summary.vulnerable > 0} count={s.summary.vulnerable || undefined} /></td>
                  <td>{s.summary.functions.length}</td>
                  <td className="small">
                    {s.summary.ai > 0 && <><OriginBadge origin="ai" /> {s.summary.ai} </>}
                    {s.summary.human > 0 && <><OriginBadge origin="human" /> {s.summary.human}</>}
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
