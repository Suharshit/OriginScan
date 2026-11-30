import Link from "next/link";
import { notFound } from "next/navigation";
import { Bar, Kpi, OriginBadge } from "@/components/Badges";
import { prScans } from "@/lib/db";
import { agree, ago, LEVEL_TEXT, n, pct, savedShare } from "@/lib/format";
import type { FuncRow } from "@/lib/types";

export const dynamic = "force-dynamic";

function blob(repo: string, sha: string, file: string, line: number | null) {
  return `https://github.com/${repo}/blob/${sha}/${file}${line ? `#L${line}` : ""}`;
}

function FunctionCard({ f, k, repo, sha }: { f: FuncRow; k: number; repo: string; sha: string }) {
  return (
    <div className={`panel fn ${f.vulnerable ? "vuln" : ""}`}>
      <div className="fn-head">
        <h3 style={{ margin: 0 }}>
          {f.vulnerable ? "🔴" : "🟢"}{" "}
          <a href={blob(repo, sha, f.file, f.start_line)}><code>{f.name}</code></a>{" "}
          <span className="small muted">{f.file}</span>
        </h3>
        <OriginBadge origin={f.origin} />
      </div>
      <p style={{ margin: "8px 0 0" }}>
        {f.vulnerable ? (
          <>
            <b>Vulnerable</b>{f.cwe && <> · <a href={`https://cwe.mitre.org/data/definitions/${f.cwe.replace("CWE-", "")}.html`}>{f.cwe}</a></>}
            {f.line && <> · <a href={blob(repo, sha, f.file, f.line)}>line {f.line}</a></>}
          </>
        ) : (
          <b>Looks safe</b>
        )}{" "}
        <span className="muted small">({agree(f.confidence, k)})</span>
      </p>
      <div className="steps" aria-label="How much code it read">
        {f.levels.map((lv, i) => (
          <span key={lv} style={{ display: "contents" }}>
            {i > 0 && <span className="arrow">→</span>}
            <span className="step">
              <b>{lv}: {LEVEL_TEXT[lv] || lv}</b>
              {agree(f.confidences[i], k)}
              {i < f.levels.length - 1 && <span className="muted"> · not sure, read more</span>}
            </span>
          </span>
        ))}
      </div>
      <p className="small muted" style={{ margin: 0 }}>
        Who wrote it: {f.origin_evidence.length ? f.origin_evidence.join("; ") : "no AI marker in its commits"} ·
        code read: {n(f.tokens)} tokens
      </p>
    </div>
  );
}

export default async function PullPage({
  params,
}: {
  params: Promise<{ owner: string; name: string; number: string }>;
}) {
  const { owner, name, number } = await params;
  const repo = `${owner}/${name}`;
  const pr = Number(number);
  if (!Number.isInteger(pr) || pr < 1) notFound();
  const scans = await prScans(repo, pr);
  if (scans.length === 0) {
    return (
      <>
        <p className="small"><Link href="/">← Overview</Link></p>
        <h1>{repo} #{pr}</h1>
        <div className="panel empty"><p>No review for this pull request yet.</p></div>
      </>
    );
  }
  const s = scans[0];
  const sum = s.summary;
  const det = s.report?.detector || {};
  const saved = savedShare(sum.context_tokens, sum.l3_baseline_tokens);
  const vulnFirst = [...sum.functions].sort((a, b) => Number(b.vulnerable) - Number(a.vulnerable));

  return (
    <>
      <p className="small">
        <Link href="/">← Overview</Link> · <Link href={`/repos/${repo}`}>{repo}</Link>
      </p>
      <h1>#{pr} {s.pr_title || "(no title)"}</h1>
      <p className="muted small">
        {s.author && <>by {s.author} · </>}
        commit <code>{s.head_sha.slice(0, 7)}</code> · reviewed {ago(s.created_at)}
        {s.pr_url && <> · <a href={s.pr_url}>Open on GitHub</a></>}
      </p>

      <div className={`banner ${sum.vulnerable ? "bad" : "good"}`}>
        {sum.vulnerable
          ? `⚠️ ${sum.vulnerable} of ${sum.functions.length} changed functions look vulnerable`
          : `✅ No vulnerabilities found in ${sum.functions.length} changed function${sum.functions.length === 1 ? "" : "s"}`}
      </div>

      <div className="grid g4">
        <Kpi value={n(sum.functions.length)} label="changed functions checked" />
        <Kpi value={`${sum.ai} / ${sum.human}`} label="🤖 AI-written / 👤 human-written" />
        <Kpi value={n(sum.context_tokens)} label="tokens of code read" />
        <Kpi value={saved === null ? "–" : pct(saved)} label="less than reading everything in full" />
      </div>

      {sum.l3_baseline_tokens ? (
        <div className="panel" style={{ marginTop: 14 }}>
          <h3>Code read, compared with reading everything</h3>
          <div className="small" style={{ margin: "8px 0 4px" }}>OriginScan: {n(sum.context_tokens)} tokens</div>
          <Bar share={sum.context_tokens / sum.l3_baseline_tokens} />
          <div className="small" style={{ margin: "10px 0 4px" }}>Always reading all connected code: {n(sum.l3_baseline_tokens)} tokens</div>
          <Bar share={1} tone="bad" />
          <p className="small muted" style={{ marginTop: 8 }}>
            It starts with just the changed function and reads the whole file (L2) or the connected code (L3) only
            when its {sum.k} independent runs disagree.
          </p>
        </div>
      ) : null}

      <h2>Changed functions</h2>
      <div className="stack grid">
        {vulnFirst.map((f) => (
          <FunctionCard key={f.slot_id} f={f} k={sum.k} repo={repo} sha={s.head_sha} />
        ))}
      </div>

      <p className="small muted" style={{ marginTop: 18 }}>
        Detector: {det.kind === "llm" ? <code>{det.model_id}</code> : "demo mode (no AI model)"}
        {det.kind === "llm" && <>, {sum.k} runs per check</>}
        {s.report?.errors?.length ? <> · {s.report.errors.length} function(s) could not be checked</> : null}
      </p>

      {scans.length > 1 && (
        <>
          <h2>Earlier reviews of this pull request</h2>
          <div className="panel table-wrap" style={{ padding: 0 }}>
            <table>
              <thead><tr><th>Commit</th><th>Result</th><th>Functions</th><th>Reviewed</th></tr></thead>
              <tbody>
                {scans.slice(1).map((o) => (
                  <tr key={o.id}>
                    <td><code>{o.head_sha.slice(0, 7)}</code></td>
                    <td>{o.summary.vulnerable ? `🔴 ${o.summary.vulnerable} vulnerable` : "🟢 Looks safe"}</td>
                    <td>{o.summary.functions.length}</td>
                    <td className="small muted">{ago(o.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
