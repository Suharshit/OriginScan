// Shapes sent by `originscan upload` (src/originscan/report/pr_comment.py: summarize).

export type Origin = "ai" | "human" | "unknown";
export type Level = "L1" | "L2" | "L3";

export interface FuncRow {
  slot_id: string;
  name: string;
  file: string;
  start_line: number | null;
  origin: Origin;
  origin_evidence: string[];
  levels: Level[];
  confidences: number[];
  vulnerable: boolean;
  cwe: string | null;
  line: number | null;
  confidence: number;
  tokens: number;
  input_tokens: number;
}

export interface Summary {
  functions: FuncRow[];
  k: number;
  vulnerable: number;
  ai: number;
  human: number;
  context_tokens: number;
  l3_baseline_tokens: number | null;
  input_tokens: number;
}

export interface Detector {
  kind?: "fake" | "llm";
  role?: string | null;
  model_id?: string;
  k?: number;
}

export interface ScanRow {
  id: number;
  repo: string;
  pr_number: number;
  head_sha: string;
  pr_title: string | null;
  pr_url: string | null;
  author: string | null;
  summary: Summary;
  report?: { detector?: Detector; errors?: string[] };
  created_at: string;
}

export interface IngestPayload {
  repo: string;
  pr_number: number;
  head_sha: string;
  pr_title?: string;
  pr_url?: string;
  author?: string;
  summary: Summary;
  report: Record<string, unknown>;
}
