import Link from "next/link";
import { notFound } from "next/navigation";
import { Bar, Kpi, OriginBadge, ResultBadge } from "@/components/Badges";
import { prScans } from "@/lib/db";
import { agree, ago, LEVEL_TEXT, n, pct, savedShare } from "@/lib/format";
import type { FuncRow } from "@/lib/types";

export const dynamic = "force-dynamic";

function blob(repo: string, sha: string, file: string, line: number | null) {
  return `https://github.com/${repo}/blob/${sha}/${file}${line ? `#L${line}` : ""}`;
}

const ORIGIN_WORD = { ai: "AI", human: "Human", unknown: "Unknown" } as const;

function FunctionCard({ f, k, repo, sha }: { f: FuncRow; k: number; repo: string; sha: string }) {
  const evidence = f.origin_evidence.length ? f.origin_evidence.join("; ") : "no AI marker in its commits";
  return (
    <div className={`panel fn ${f.vulnerable ? "vuln" : ""}`}>
      <div className="fn-head">
        <h3 style={{ margin: 0 }}>
          <a href={blob(repo, sha, f.file, f.start_line)}><code>{f.name}</code></a>{" "}
          <span className="small muted mono">{f.file}</span>
        </h3>
        <span style={{ display: "inline-flex", gap: 6 }}>
          <OriginBadge origin={f.origin} />
          <ResultBadge vulnerable={f.vulnerable} />
        </span>
      </div>
      <p style={{ margin: "10px 0 0" }}>
        {f.vulnerable ? (
          <>
            Likely{" "}
            {f.cwe ? (
              <a href={`https://cwe.mitre.org/data/definitions/${f.cwe.replace("CWE-", "")}.html`}>{f.cwe}</a>
            ) : "vulnerability"}
            {f.line && <> at <a href={blob(repo, sha, f.file, f.line)}>line {f.line}</a></>}.
          </>
        ) : (
          <>No vulnerability found.</>
        )}{" "}
        <span className="muted small">{agree(f.confidence, k)}.</span>
      </p>
      <div className="steps" aria-label="How much code it read">
        {f.levels.map((lv, i) => {
          const unsure = i < f.levels.length - 1;
          return (
            <span key={lv} style={{ display: "contents" }}>
              {i > 0 && <span className="arrow">→</span>}
              <span className={`step ${unsure ? "unsure" : ""}`}>
                <span className="label">{lv} · {LEVEL_TEXT[lv] || lv}</span>
                {agree(f.confidences[i], k)}{unsure && <span className="muted"> · read more</span>}
              </span>
            </span>
          );
        })}
      </div>
      <p className="origin-line">
        <b>ORIGIN →</b> {ORIGIN_WORD[f.origin]} · {evidence}
        {f.line && <> · line {f.line}</>} · {n(f.tokens)} tokens read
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
        <p className="label"><Link href="/">Overview</Link> / <span className="mono">{repo}</span></p>
        <h1>#{pr}</h1>
        <div className="panel empty"><p>No review for this pull request yet.</p></div>
      </>
    );
  }
  const s = scans[0];
  const sum = s.summary;
  const det = s.report?.detector || {};
  const saved = savedShare(sum.context_tokens, sum.l3_baseline_tokens);
  const vulnFirst = [...sum.functions].sort((a, b) => Number(b.vulnerable) - Number(a.vulnerable));
  const fnWord = (c: number) => `function${c === 1 ? "" : "s"}`;

  return (
    <>
      <p className="label">
        <Link href="/">Overview</Link> / <Link href={`/repos/${repo}`}>{repo}</Link> / #{pr}
      </p>
      <h1>{s.pr_title || "(no title)"}</h1>
      <p className="muted small">
        {s.author && <>by {s.author} · </>}
        commit <code>{s.head_sha.slice(0, 7)}</code> · reviewed {ago(s.created_at)}
        {s.pr_url && <> · <a href={s.pr_url}>Open on GitHub</a></>}
      </p>

      <div className={`banner ${sum.vulnerable ? "bad" : "good"}`}>
        {sum.vulnerable ? (
          <><span className="chip c-critical">Critical</span> {sum.vulnerable} of {sum.functions.length} changed {fnWord(sum.functions.length)} look vulnerable.</>
        ) : (
          <><span className="chip c-clear">Clear</span> No vulnerability found in {sum.functions.length} changed {fnWord(sum.functions.length)}.</>
        )}
      </div>

      <div className="grid g4">
        <Kpi value={n(sum.functions.length)} label="Functions checked" />
        <Kpi value={`${sum.ai} / ${sum.human}`} label="AI / human written" />
        <Kpi value={n(sum.context_tokens)} label="Tokens of code read" />
        <Kpi value={saved === null ? "–" : pct(saved)} label="Less than a full check" />
      </div>

      {sum.l3_baseline_tokens ? (
        <div className="panel" style={{ marginTop: 12 }}>
          <div className="label">Code read vs a full check</div>
          <div className="row"><span>OriginScan</span><span className="mono">{n(sum.context_tokens)}</span></div>
          <Bar share={sum.context_tokens / sum.l3_baseline_tokens} />
          <div className="row"><span>Full check: all connected code, every function</span><span className="mono">{n(sum.l3_baseline_tokens)}</span></div>
          <Bar share={1} tone="muted" />
          <p className="small muted" style={{ margin: "12px 0 0" }}>
            Starts with the changed function. Reads the whole file (L2) or the connected code (L3) only when its{" "}
            {sum.k} independent runs disagree.
          </p>
        </div>
      ) : null}

      <h2>Changed functions</h2>
      <div className="grid">
        {vulnFirst.map((f) => (
          <FunctionCard key={f.slot_id} f={f} k={sum.k} repo={repo} sha={s.head_sha} />
        ))}
      </div>

      <p className="label" style={{ marginTop: 20 }}>
        Detector · {det.kind === "llm" ? <span className="mono" style={{ textTransform: "none" }}>{det.model_id}</span> : "demo mode, no AI model"}
        {det.kind === "llm" && <> · {sum.k} runs per check</>}
        {s.report?.errors?.length ? <> · {s.report.errors.length} not checked</> : null}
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
                    <td><ResultBadge vulnerable={o.summary.vulnerable > 0} count={o.summary.vulnerable || undefined} /></td>
                    <td className="mono">{o.summary.functions.length}</td>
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
