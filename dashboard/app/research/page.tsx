import { readFile } from "node:fs/promises";
import path from "node:path";
import { Bar } from "@/components/Badges";
import { n, pct } from "@/lib/format";

export const metadata = { title: "Research · OriginScan" };
export const dynamic = "force-dynamic";

interface PilotRow {
  detector: string;
  origin: string;
  level: string;
  versions: number;
  calls: number;
  accuracy: number;
  recall: number;
  specificity: number;
  agreement: number;
  unanimous: number;
  ctx_tokens: number;
  in_tokens: number;
  failed: number;
}

/** analysis/out/pilot_table.csv, copied to dashboard/data/ when the mini grid has run. */
async function pilot(): Promise<PilotRow[] | null> {
  try {
    const text = await readFile(path.join(process.cwd(), "data", "pilot_table.csv"), "utf-8");
    const [head, ...lines] = text.trim().split(/\r?\n/);
    const cols = head.split(",");
    return lines.map((l) => {
      const v = l.split(",");
      const o: Record<string, string | number> = {};
      cols.forEach((c, i) => {
        o[c] = ["detector", "origin", "level"].includes(c) ? v[i] : Number(v[i]);
      });
      return o as unknown as PilotRow;
    });
  } catch {
    return null;
  }
}

const QUESTIONS = [
  ["Origin", "For the same task in the same place, does the detector do better or worse on AI-written code than on human code?"],
  ["Context", "As it reads more surrounding code, how do accuracy and cost change, and is that different for AI code?"],
  ["Policy", "With the same budget, does a rule that knows who wrote the code beat a rule that only uses the model's confidence?"],
];

export default async function Research() {
  const rows = await pilot();
  const fake = rows?.every((r) => r.detector === "fake");

  return (
    <>
      <h1>The research behind it</h1>
      <p className="muted" style={{ maxWidth: 760 }}>
        Each test case is a real security fix from an open-source C/C++ project: the function before the fix
        (vulnerable) and after it (safe). AI-written versions of the same function are placed in exactly the same
        spot, so any difference comes from who wrote it, not where it sits.
      </p>

      <h2>Questions</h2>
      <div className="grid g2">
        {QUESTIONS.map(([t, q]) => (
          <div key={t} className="panel"><h3>{t}</h3><p className="small muted">{q}</p></div>
        ))}
      </div>

      <h2>Pilot results</h2>
      {!rows || rows.length === 0 ? (
        <div className="panel empty">
          <p><b>Coming after the pilot run.</b></p>
          <p className="small muted">
            10 functions × before/after the fix × 3 amounts of code × 3 runs = 180 checks. The table appears here as soon
            as it has run.
          </p>
        </div>
      ) : (
        <>
          {fake && <p className="alert">These numbers come from a demo run without an AI model; they say nothing about detection.</p>}
          <div className="grid g2">
            {rows.map((r) => (
              <div key={`${r.detector}-${r.origin}-${r.level}`} className="panel">
                <h3>
                  {r.level} · {r.origin === "all" ? "all code" : r.origin}{" "}
                  <span className="small muted">({r.detector})</span>
                </h3>
                <div className="small" style={{ display: "flex", justifyContent: "space-between" }}>
                  <span>Accuracy</span><b>{pct(r.accuracy)}</b>
                </div>
                <Bar share={r.accuracy} tone="good" />
                <div className="small" style={{ display: "flex", justifyContent: "space-between", marginTop: 8 }}>
                  <span>All three runs agree</span><b>{pct(r.unanimous)}</b>
                </div>
                <Bar share={r.unanimous} />
                <p className="small muted" style={{ marginTop: 8, marginBottom: 0 }}>
                  Found {Number.isNaN(r.recall) ? "–" : pct(r.recall)} of the vulnerable versions ·
                  cleared {Number.isNaN(r.specificity) ? "–" : pct(r.specificity)} of the fixed ones ·
                  {" "}{n(Math.round(r.ctx_tokens))} tokens of code on average · {r.versions} versions
                </p>
              </div>
            ))}
          </div>
        </>
      )}
    </>
  );
}
