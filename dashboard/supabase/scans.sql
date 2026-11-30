-- Applied to the originscan-hub Supabase project on 2026-11-30 (migration dashboard_scans).
create table if not exists public.scans (
  id bigserial primary key,
  repo text not null,
  pr_number integer not null,
  head_sha text not null,
  pr_title text,
  pr_url text,
  author text,
  summary jsonb not null,
  report jsonb not null,
  created_at timestamptz not null default now(),
  unique (repo, pr_number, head_sha)
);
create index if not exists scans_repo_pr_created on public.scans (repo, pr_number, created_at desc);
create index if not exists scans_created on public.scans (created_at desc);
-- No policies: only the dashboard server (service_role key) reads and writes.
alter table public.scans enable row level security;
