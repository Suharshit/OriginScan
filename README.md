# OriginScan

> **Vulnerability scanner that adapts context depth based on code provenance.**

OriginScan studies whether knowing who wrote code (human or AI) should change how much surrounding context a vulnerability detector reads, and ships a pull-request scanner that applies the answer. One Python codebase serves both the research study and the tool.

**Status (Nov 28, 2026 · Sprint 7 of 14):** the tool works end to end with a placeholder detector (P4, complete). The experiment pipeline is partly built: the data model, corpus resolver, dev/test split, model choice, the D2 LLM detector and the Kaggle vLLM setup for the cheap detector are on `main`. Nothing has run on real data yet: the slot list, runner and results grid are next (P5). 329 tests pass and ruff is clean.

**Team hub:** [originscan-hub.vercel.app](https://originscan-hub.vercel.app) has everyone's tasks with ticks, live progress and the timeline to the viva, open PRs, and the viva plan. Team only: ask Suharshit for the passcode. Put the task ID (for example `P5-03`) in your PR title so the hub links the PR to the task.

**Next milestone: mid-term demo on Sat Dec 5**, before the viva in the week of Dec 7–13. **Gate 2 moves from Nov 29 to Sun Dec 6**, because it needs dev-split results and none exist yet. See [Mid-term demo](#mid-term-demo-dec-5), [Progress by role](#progress-by-role) and [Remaining tasks by role](#remaining-tasks-by-role).

---

## Quick Start

```bash
# Install the tool in development mode
pip install -e ".[dev]"

# Experiments (P5): adds the exp, rag and analysis extras
pip install -e ".[dev,p5]"

# Run tests
pytest tests/ -v

# Lint
ruff check src/ tests/

# Build a repo index
originscan index --repo path/to/repo

# Print context for a function
originscan context --function "func_name@path/to/file.c" --level L2

# Scan a diff file
originscan scan --diff changes.diff --repo path/to/repo

# Scan a git range
originscan scan --diff "origin/main...HEAD" --repo path/to/repo
```

Tests run offline: they use the whitespace token counter by default, and tests that need tiktoken's tokenizer file are marked `requires_tiktoken`.

## CLI Reference

```
originscan scan    --repo PATH --diff FILE_OR_RANGE [--policy policy.yaml] [--budget N]
                   [--format json,md] [--fail-on-findings] [--out DIR]

originscan context --function FUNC_ID --level L1|L2|L3 [--repo PATH]

originscan index   [--repo PATH]
```

| Command | Description |
|---|---|
| `scan` | Parse a diff (file or git range), detect provenance, choose start level via policy, run detection with escalation, produce reports |
| `context` | Print the assembled context for a function at a given level |
| `index` | Build or refresh the repo-wide symbol index |

`scan` still uses `FakeDetector`. Wiring in the real `LLMDetector` is a remaining P5 task.

## How It Works

```
C/C++ Source ──► Tree-sitter Parser ──► Repo Index & Call Graph
                                              │
                                              ▼
                                     Context Builder (L1/L2/L3)
                                              │
Git History ──► Provenance Reader ──►  ai / human / unknown
                                              │
                                              ▼
                                    Policy + Escalation Loop
                                              │
                                              ▼
                                  JSON + Markdown Reports
                                              │
                                              ▼
                                  GitHub Action PR Comment
```

### Context Levels

| Level | Contents | Default Cap |
|---|---|---|
| **L1** | Target function only | 2,000 tokens |
| **L2** | L1 + same-file types, macros, globals, helpers (priority-ordered) | 6,000 tokens |
| **L3** | L2 + cross-file callers/callees (1-2 hops, ambiguity-aware) | 15,000 tokens |

Caps are provisional and counted with `cl100k_base`. The P5 token pilot sets the final caps at about the 95th percentile of measured sizes, in `config/experiment.yaml`.

### Provenance Detection

| Signal | Example | Result |
|---|---|---|
| `Co-authored-by` trailer | `Co-authored-by: copilot[bot] <...>` | `ai` |
| Bot author pattern | `dependabot[bot]` | `ai` |
| AI tool trailer | `Generated-by: GitHub Copilot` | `ai` |
| Configured agent identity | From `config/agents.yaml` | `ai` |
| No AI signals | Regular human commits | `human` |
| No metadata (squash) | Squashed commit, no trailers | `unknown` → L1 |

### Policy and Escalation Loop

```
Start Level (from policy) → Detect → confidence < tau?
    ├── Yes → Escalate to next level (if budget allows)
    └── No  → Report finding
```

There is one start-level function, `PolicyConfig.choose_level` in `policy.py`. Its default starts **every origin at L1** (confidence-only). Origin-aware start levels will come only from the `policy.yaml` that the study exports (Sprint 11), so the tool doesn't assume the answer to RQ3 before the study gives one.

## GitHub Action

Add to `.github/workflows/originscan.yml`:

```yaml
name: OriginScan PR Scan
on:
  pull_request:
    types: [opened, synchronize]

permissions:
  contents: read
  pull-requests: write

jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0

      - uses: ./action
        with:
          fail-on-findings: 'false'
```

See [`docs/action-usage.md`](docs/action-usage.md) for full configuration.

## Experiments (research study)

The study runs every code version through each detector at L1, L2 and L3, 3 times each, and writes one row per detector call to a results grid. Policies are then compared on that grid without new API calls.

```
SecRepoBench tasks ──► slots.csv (human pre-fix / post-fix + AI versions)
                              │
                 CorpusResolver + build_context(L1/L2/L3)
                              │
                     D2 LLMDetector / D3 RagDetector   × k=3 runs
                              │
                    results grid (one CallRecord per call, Parquet)
                              │
          join labels.csv ──► statistics, policy simulator ──► policy.yaml
```

| Piece | Where | State |
|---|---|---|
| Data model (grid row, `slots.csv`, `labels.csv`, `split.csv`) | [`docs/data-model.md`](docs/data-model.md), `exp/grid.py` `CallRecord` | Frozen |
| Corpus source | SecRepoBench (318 tasks, 27 C/C++ repos), pinned by revision and sha256 | Downloaded to `data/raw/` |
| `version_id` | `srb-<task id>.<variant>`; variants are `human-pre`, `human-post` and `ai-<generator>` | Decided |
| Dev/test split | Repo is dev if SHA-256(owner/name) mod 5 = 0. 8 of 27 repos (126 slots) are dev, 192 slots are test | `data/split.csv`, not frozen yet |
| Resolver | `CorpusResolver` swaps an AI body into the fixing commit; AI versions get their own call graph for L3 | Done |
| Models | Generators: Qwen 3.8 27B (Groq), Gemma 4 31B (Google AI Studio). Detectors: Qwen2.5-Coder-14B-AWQ (vLLM on Kaggle, cheap), Nemotron 3 Ultra (OpenRouter, strong, provisional) | [`docs/setup-models.md`](docs/setup-models.md) |
| Money cap | $10 (one-time OpenRouter top-up; everything else free or self-hosted) | `config/experiment.yaml` |
| D2 detector | `LLMDetector`: robust JSON parser, per-provider throttle, retries, stops cleanly when the daily quota runs out, reply cache | Done, mocked tests |
| `slots.csv`, AI versions, runner, grid, D3, simulator | `scripts/make_slots.py`, `exp/generate.py`, `exp/run.py`, `exp/rag.py`, `exp/simulate.py` | Not started |

Every experiment decision, with its reason, is logged in [`docs/decisions.md`](docs/decisions.md). Data files live under `data/`, which is git-ignored.

## Configuration

| File | Purpose |
|---|---|
| `config/context.yaml` | Token caps, per-item limits, hops, ignore globs (P4) |
| `config/agents.yaml` | Known AI agent names/emails for provenance |
| `config/experiment.yaml` | Experiment settings: paths, split rule, caps, models, providers, k, τ, λ, money cap (P5) |
| `policy.yaml` | Level selection rules per origin and CWE family |
| `.env` (from `.env.example`) | API keys: Groq, OpenRouter, Google AI Studio, vLLM. Never committed |

## Project Structure

```
originscan/
├── pyproject.toml               # Python ≥3.11; extras: dev, exp, rag, analysis, p5
├── config/
│   ├── context.yaml             # Token caps, per-item limits, hops, ignore globs
│   ├── agents.yaml              # Known AI agent identities for provenance
│   └── experiment.yaml          # Experiment settings (P5)
├── src/originscan/
│   ├── interfaces.py            # Frozen types: Context, Finding, Level, Origin
│   ├── config.py                # YAML config loader with deterministic hashing
│   ├── policy.py                # Policy loader + the one choose_level (default all-L1)
│   ├── detectors.py             # FakeDetector + DetectorAdapter protocol
│   ├── runner.py                # Run orchestrator, choose_start, escalation loop
│   ├── context/
│   │   ├── parser.py            # C/C++ symbol extraction via tree-sitter
│   │   ├── tokens.py            # Pluggable token counter (tiktoken / whitespace)
│   │   ├── builders.py          # L1/L2/L3 context assembly with hard token caps
│   │   ├── index.py             # Repo-wide symbol index with commit-keyed cache
│   │   ├── callgraph.py         # Approximate call graph with ambiguity rule
│   │   └── diff.py              # Unified diff parser → changed functions
│   ├── provenance/
│   │   ├── git.py               # Mockable git wrapper (SubprocessGit + MockGit)
│   │   └── reader.py            # Provenance detection: ai/human/unknown
│   ├── cli/
│   │   └── main.py              # Typer CLI: scan, context, index
│   ├── report/
│   │   ├── json_report.py       # RunResult → JSON report
│   │   └── markdown_report.py   # RunResult → Markdown PR comment
│   └── exp/                     # Experiments (P5)
│       ├── corpus.py            # Loaders, normalize_repo, CorpusResolver
│       ├── grid.py              # CallRecord (one grid row per detector call)
│       ├── llm.py               # D2 LLMDetector + reply parser
│       ├── generate.py          # AI-version generator (stub)
│       ├── rag.py               # D3 RagDetector (stub)
│       ├── run.py               # Experiment runner (stub)
│       ├── budget.py            # Cost tracker + money cap (stub)
│       ├── simulate.py          # Policy simulator (stub)
│       └── prompts/             # Versioned detector prompts
├── scripts/
│   ├── make_split.py            # Writes data/split.csv from the hash rule
│   ├── smoke_models.py          # One call per provider; --big tests an L3-size prompt
│   ├── try_detector.py          # Run LLMDetector on one function
│   └── spike_treesitter.py      # P4's tree-sitter spike
├── notebooks/
│   └── kaggle_vllm_pilot.ipynb  # vLLM on Kaggle 2× T4 for the cheap detector
├── analysis/                    # Statistics and figure scripts (empty)
├── data/                        # git-ignored: raw/, split.csv, cache/, later slots.csv, grid/
├── action/
│   └── action.yml               # GitHub Action composite action
├── tests/                       # 329 tests across 17 test modules
│   └── fixtures/                # C/C++ test files + multi-file repo
├── docs/                        # see Documentation below
└── .github/workflows/ci.yml     # pytest + ruff on every branch
```

## Tech Stack

| Layer | Choice |
|---|---|
| Language | Python ≥3.11 (CI) / 3.12 (local dev) |
| Parsing | tree-sitter 0.24.0, tree-sitter-c 0.23.2, tree-sitter-cpp 0.23.2 |
| Tokens | tiktoken (cl100k_base, pluggable) |
| CLI | Typer |
| Config | PyYAML |
| LLM calls | OpenAI-compatible client for Groq, OpenRouter, Google AI Studio and vLLM |
| Results grid | Parquet (pyarrow / pandas) |
| CI | GitHub Actions (pytest, ruff) on every branch |

## Development

```bash
# Run the full check suite
ruff check src/ tests/
pytest tests/ -v --tb=short

# Run a specific test module
pytest tests/test_builders.py -v

# Lint and fix
ruff check --fix src/ tests/
```

Work happens on short-lived branches (for example `p5/<task>`) that are squash-merged into `main`. `main` is protected.

## Documentation

| Document | Description |
|---|---|
| [`context-design.md`](docs/context-design.md) | L1/L2/L3 design, priority ordering, truncation rules |
| [`using-build-context.md`](docs/using-build-context.md) | How P5 calls `build_context` |
| [`callgraph-limits.md`](docs/callgraph-limits.md) | Known call graph limitations |
| [`limitations.md`](docs/limitations.md) | Full limitations of the research prototype |
| [`action-usage.md`](docs/action-usage.md) | GitHub Action setup and configuration |
| [`interface-changes.md`](docs/interface-changes.md) | Change log for the frozen interfaces |
| [`data-model.md`](docs/data-model.md) | Grid row and input file formats (frozen) |
| [`decisions.md`](docs/decisions.md) | Every experiment decision with its reason |
| [`setup-models.md`](docs/setup-models.md) | Accounts, keys and free-tier limits for each model provider |
| [`paper-context-section.md`](docs/paper-context-section.md) | Paper draft: Methods, context builder |
| [`paper-tool-section.md`](docs/paper-tool-section.md) | Paper draft: OriginScan tool |
| [`progress.md`](docs/progress.md) | P4's phase-by-phase completion log |

## Research Prototype

This is a research prototype for the OriginScan study. It scans only
repositories the team owns or forks.
See `.agent/prd.md` for the full specification.

## License

MIT

---

## Progress by role

Only work that is in this repository is listed here. If your work lives somewhere else (Overleaf, the shared drive), add a link to your row.

| Role | Done so far |
|---|---|
| **P1** Research lead & writer | Nothing in the repo yet (pre-registration, related work and statistics scripts are not committed). |
| **P2** Data lead | Nothing in the repo yet. P5 has built stand-ins for the parts the pipeline needs now: the SecRepoBench task file, pinned by revision and sha256, and `split.csv`, made by the repo-hash rule. |
| **P3** Labels & static lead | Nothing in the repo yet. The provenance reader, originally P3's tool piece, was built by P4 (`provenance/`). |
| **P4** Context & tool lead | All 8 tool phases complete: tree-sitter parser, token counter, L1/L2/L3 builders with hard caps, repo index and call graph, diff parser, provenance reader, `scan`/`context`/`index` CLI, JSON and Markdown reports, policy loader with CWE overrides, escalation loop with budget cap, GitHub Action, docs and paper drafts. #2 wired `scan` end to end and made tests run offline. |
| **P5** Experiments lead | #1: `main`, CI on every branch, `exp/` layout, extras. #3: dev/test split. #4–#5: data model and `CallRecord`. #6: one `choose_start`, default all-L1. #7–#8: `CorpusResolver`, and AI versions get their own L3 call graph. #9: `version_id` and `code_path` formats. #10: models and the $10 money cap. #11: D2 `LLMDetector`. #12: cheap detector on Kaggle vLLM, with pilot throughput results. |

## Mid-term demo (Dec 5)

What the demo shows:

1. **Live tool:** `originscan scan` on a PR in the team's demo repo with the real `LLMDetector`. The report shows each function's origin, start level, escalation, verdict, CWE, confidence and tokens; the GitHub Action posts it as a PR comment.
2. **First real results:** a mini grid on 10 dev slots (human pre-fix and post-fix) × L1/L2/L3 × 3 runs with the cheap detector, 180 calls. Human labels come from the benchmark (pre-fix = vulnerable, post-fix = safe), so no labelling is needed. Output: accuracy, 3-run agreement and tokens by level.
3. **Stretch:** AI versions (g2) for the same 10 slots, shown as verdicts only until they are labelled.

| Role | Demo tasks (due Dec 4) |
|---|---|
| **P1** | Pre-registration v1 tagged **before the mini run (Dec 1)**; viva slides; slide-ready related-work table; chair Gate 2 on Dec 6 |
| **P2** | Pick 10 dev slots from small repos and clone each at the fixing commit and its parent; *stretch:* generation prompt and g2 runs |
| **P3** | *Stretch:* Cppcheck and Flawfinder on the 10 slots as a static baseline row; provisional read of the AI versions |
| **P4** | Demo repo and PR (one AI-trailer commit, one human commit); Action posts a live comment; demo script; L3 token check against vLLM's 16,384 limit |
| **P5** | D2 prompt file; `make_slots.py` for the 10 slots; minimal `exp/run.py` with Parquet grid; Kaggle run; `analysis/pilot_table.py`; `scan --detector llm` |

Tasks below marked `⏸ post-demo` are out of scope for the demo and continue on the normal plan to Jan 17.

## Remaining tasks by role

From the team sprint plan, as of **Sprint 7 (Nov 23–29)**. "Overdue" means the sprint has passed and nothing is in the repo. If the work was done elsewhere, tick it and link it.

The rule for overlaps: P5 builds a stand-in for anything the pipeline needs and can't wait for. When a teammate's version arrives, the duplicate rule in `docs/decisions.md` decides which copy the paper uses, and that choice is logged.

### P1 · Research lead & writer

- [ ] **Overdue, demo:** pre-registration v1 (RQs, H1–H4, fallbacks F1–F7, equivalence margins, test list), **frozen with a git tag before the mini run on Dec 1**
- [ ] **Overdue:** related-work draft and the comparison table, checked against the full papers (demo: slide-ready table only)
- [ ] **Overdue:** statistics scripts v0 on simulated data (mixed-effects origin × level, McNemar, bootstrap CIs, Holm), reviewed by P5 `⏸ post-demo`
- [ ] **Overdue:** second labeller on P3's stratified sample `⏸ post-demo`
- [ ] Sprint 7: Gate 2 slide; chair the **Gate 2 meeting, moved to Dec 6**. Power estimate `⏸ post-demo`
- [ ] Sprint 8: Results section skeleton (tables generated by script) `⏸ post-demo`
- [ ] Sprint 9: fallback scripts F1 (TOST), F2 (answer flips), F5 (run-to-run consistency) `⏸ post-demo`
- [ ] Sprint 10: H1 and H2 on the test grid, first results tables `⏸ post-demo`
- [ ] Sprint 11: F3 (calibration), F4 (right for the right reason), F6 (cheapest good-enough level); Discussion draft `⏸ post-demo`
- [ ] Sprint 12: check that every number traces to a script and a run ID `⏸ post-demo`
- [ ] Sprints 13–14: abstract, introduction, conclusion, integrate the draft; final literature search; submit `⏸ post-demo`

### P2 · Data lead

- [ ] **Overdue:** count how many of SecRepoBench's 318 tasks build and pass their tests. P5's plan B labels need this now, because the Nov 15 cut-off has passed `⏸ post-demo`
- [ ] **Overdue:** request LLMVul and AIDev and check their licences `⏸ post-demo`
- [ ] **Overdue:** AI generation prompt template and generation batches for both generators. P5's `exp/generate.py` is the stand-in and is not written yet, so agree with P5 who runs it (demo stretch: g2 on the 10 demo slots only)
- [ ] **Overdue:** memorisation check (F7): a similarity score for every AI version `⏸ post-demo`
- [ ] **Overdue:** tag `corpus-v1.0` and draft the datasheet. Note that `split.csv` already exists (P5) and freezes when tuning starts `⏸ post-demo`
- [ ] Sprint 7, demo: clone the 10 demo slots' repos; fix data problems the mini run finds. Replication scripts `⏸ post-demo`
- [ ] Sprint 8: replication scripts and Docker image v0 (pre-download tiktoken's file so runs work offline) `⏸ post-demo`
- [ ] Sprints 9–10: LLMVul real-world check and sample list; detector runs on the sample with P5; release checklist `⏸ post-demo`
- [ ] Sprint 11: publish the dataset (Zenodo or GitHub) with the final datasheet `⏸ post-demo`
- [ ] Sprint 12: replication package v1 (Docker plus a fresh clone reproduces the main tables) `⏸ post-demo`
- [ ] Sprints 13–14: Methods: data and the artifacts section; final replication package and links `⏸ post-demo`

### P3 · Labels & static lead

- [ ] **Overdue:** static tool timing table (Semgrep, Cppcheck, Flawfinder, CodeQL if it builds). Demo stretch: Cppcheck and Flawfinder on the 10 demo slots
- [ ] **Overdue:** labelling protocol (vulnerable / safe / broken), reviewed by P1 `⏸ post-demo`
- [ ] **Overdue:** security-test harness on human pre-fix and post-fix versions (pre-fix must fail, post-fix must pass) `⏸ post-demo`
- [ ] **Overdue:** label AI versions (batches 1 and 2); draw the stratified sample for the second rater `⏸ post-demo`
- [ ] **Overdue:** Cohen's κ (≥ 0.6, target 0.75) and the final `labels.csv` (`version_id`, `label_vulnerable`, `label_cwe`, `label_source`; see `docs/data-model.md`). **Tell P5 the status now.** Without AI labels, P5 starts plan B (Docker security tests) and RQ1–RQ3 can't be answered for AI code `⏸ post-demo`
- [ ] Sprint 7: D1 static tools on dev; re-check labels where every detector disagrees. Review P4's provenance reader rather than designing a new one `⏸ post-demo`
- [ ] Sprint 8: D1 static tools on the test split `⏸ post-demo`
- [ ] Sprint 9: static adapter (Semgrep behind `DetectorAdapter`); dashboard mock-up `⏸ post-demo`
- [ ] Sprints 10–12: dashboard v0, v1, then deploy (Streamlit, reading the results grid); test P2's replication package on a clean machine `⏸ post-demo`
- [ ] Sprints 13–14: Methods: labels; threats to validity (with P1); poster `⏸ post-demo`

### P4 · Context & tool lead

- [ ] Acknowledge the interface change in `docs/interface-changes.md` (`choose_start` delegates to `policy.py`) and the new all-L1 default policy (demo)
- [ ] Agree the final token caps with P5 after the token pilot. Note that an L3 near 15k `cl100k_base` tokens measured about 16.2k Qwen tokens, which is over vLLM's 16,384 limit (demo: check on the 10 slots)
- [ ] Sprint 6–7: fix integration bugs from P5's mini run (demo). Methods: context draft `⏸ post-demo`
- [ ] Sprint 7: support the pilot (context bugs, cap checks); take one pilot task off P5. Helping with Docker builds for plan B labels is the most useful task `⏸ post-demo`
- [ ] If the pilot shows it is slow: rebuild only the call-graph edges that touch the swapped file for AI versions, instead of a full rebuild per version `⏸ post-demo`
- [ ] **Pulled forward to the demo:** demo repo and PR; GitHub Action posting a comment on it; demo script
- [ ] Sprint 12: demo scan of a real PR with the real `policy.yaml`; tool README `⏸ post-demo`
- [ ] Sprints 13–14: Methods: context; OriginScan section; demo video (2–3 minutes) `⏸ post-demo`

### P5 · Experiments lead

- [ ] **Overdue:** `scripts/make_slots.py`, which writes human-version rows to `slots.csv`, and clones of the repos at each fixing commit and its parent (demo: the 10 demo slots first)
- [ ] **Overdue:** token pilot on 20 dev slots; caps at about the 95th percentile, re-counted with each model's tokenizer; budget table with 3 options (demo: sizes measured on the mini run)
- [ ] **Overdue decisions:** token caps; confidence signal for escalation (3-run agreement); **plan B labels (cut-off Nov 15)**
- [ ] `exp/generate.py`; AI versions (g1, g2) for dev slots; copy check (demo stretch: g2 on 10 slots)
- [ ] D2 prompt as a versioned file (`exp/prompts/d2_v1.txt`); fixed temperatures in config; parser checked on 50 real replies (demo)
- [ ] D3 `RagDetector`: leak-free example index, embedding choice, example tokens logged separately `⏸ post-demo`
- [ ] **Overdue, demo:** runner (`exp/run.py`), Parquet grid, resume, budget guard, run manifest, `grid.py check`, `analysis/join_labels.py`; **dry run on 10 dev slots** and cost compared with the budget
- [ ] Sprint 7: full dev grid; agreement confidence; tune τ, λ and P-Origin start levels; freeze the split; Gate 2 note. All of these are committed before any test run `⏸ post-demo`
- [ ] Sprints 8–10: test-split runs (cheap detector k=3 at all levels, strong detector 1 run, D3); LLMVul sample; RQ4 only if money remains; completeness check with 0 gaps; cost summary `⏸ post-demo`
- [ ] Sprint 11: policy simulator with all policies, including noisy origin; Pareto curves at equal budgets; export `policy.yaml` `⏸ post-demo`. In the CLI (pulled forward to the demo): run `LLMDetector` in `scan`, escalate on 3-run agreement, pass the CWE family to the start level, count output tokens in the budget, add CLI tests
- [ ] Sprint 12: `make results` rebuilds every table and figure; metrics with repo-level bootstrap; McNemar with Holm; H2 regression with repo-clustered errors; fallbacks F2, F5, F6, F7 `⏸ post-demo`
- [ ] Sprints 13–14: Results section (RQ1–RQ3, plus RQ4 and fallbacks as needed); check every number in the PDF against the scripts `⏸ post-demo`
