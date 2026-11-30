import type { Origin } from "@/lib/types";

export function OriginBadge({ origin }: { origin: Origin }) {
  if (origin === "ai") return <span className="chip c-ai" title="Written with an AI assistant">AI</span>;
  if (origin === "human") return <span className="chip c-human" title="Written by a person">Human</span>;
  return <span className="chip c-unknown" title="Author could not be determined">Unknown</span>;
}

export function ResultBadge({ vulnerable, count }: { vulnerable: boolean; count?: number }) {
  if (vulnerable) {
    return <span className="chip c-critical">{count !== undefined ? `${count} critical` : "Critical"}</span>;
  }
  return <span className="chip c-clear">Clear</span>;
}

export function Kpi({ value, label }: { value: string; label: string }) {
  return (
    <div className="panel">
      <div className="kpi">{value}</div>
      <div className="label kpi-label">{label}</div>
    </div>
  );
}

export function Bar({ share, tone }: { share: number; tone?: "bad" | "muted" }) {
  const w = Math.max(0, Math.min(1, share)) * 100;
  return (
    <div className={`bar ${tone || ""}`} role="img" aria-label={`${Math.round(w)}%`}>
      <i style={{ width: `${w}%` }} />
    </div>
  );
}
