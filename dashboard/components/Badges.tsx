import type { Origin } from "@/lib/types";

export function OriginBadge({ origin }: { origin: Origin }) {
  if (origin === "ai") return <span className="badge b-ai">🤖 AI-written</span>;
  if (origin === "human") return <span className="badge b-human">👤 Human-written</span>;
  return <span className="badge b-unknown">❔ Unknown author</span>;
}

export function ResultBadge({ vulnerable, count }: { vulnerable: boolean; count?: number }) {
  if (vulnerable) {
    return <span className="badge b-bad">🔴 {count !== undefined ? `${count} vulnerable` : "Vulnerable"}</span>;
  }
  return <span className="badge b-good">🟢 Looks safe</span>;
}

export function Kpi({ value, label }: { value: string; label: string }) {
  return (
    <div className="panel">
      <div className="kpi">{value}</div>
      <div className="kpi-label">{label}</div>
    </div>
  );
}

export function Bar({ share, tone }: { share: number; tone?: "bad" | "good" }) {
  const w = Math.max(0, Math.min(1, share)) * 100;
  return (
    <div className={`bar ${tone || ""}`} role="img" aria-label={`${Math.round(w)}%`}>
      <i style={{ width: `${w}%` }} />
    </div>
  );
}
