export function n(x: number): string {
  return x.toLocaleString("en-US");
}

export function pct(x: number): string {
  return `${Math.round(x * 100)}%`;
}

export function agree(conf: number, k: number): string {
  if (k <= 1) return pct(conf);
  return `${Math.round(conf * k)}/${k} runs agree`;
}

export function ago(iso: string): string {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

export const LEVEL_TEXT: Record<string, string> = {
  L1: "the function",
  L2: "the whole file",
  L3: "the connected code",
};

export function savedShare(used: number, baseline: number | null): number | null {
  if (!baseline || baseline <= 0) return null;
  return Math.max(0, 1 - used / baseline);
}
