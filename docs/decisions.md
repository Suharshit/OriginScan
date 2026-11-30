# Decision Log (P5)

One entry per decision, written the day it is made. Newest at the bottom.
Format: date · decision · rule/reason · where it lives.

| Decision | Rule | Decide by | Status |
| --- | --- | --- | --- |
| Grid row and input file formats | As listed in P5 Phase 1 | Oct 20 | Decided Oct 26 |
| Data source | SecRepoBench; PrimeVul pairs if its format is unusable | Oct 22 | Decided Oct 26 |
| Dev/test split | Repo is dev if hash(repo name) mod 5 = 0 | Oct 22 | Decided Oct 26 |
| Duplicate rule | Keep the copy that runs on real data, passes tests and matches the data model | — | Decided Oct 26 |
| `version_id`, `code_path`, AI base commit | `<slot_id>.<variant>`; `code_path` = stored body; AI bodies go into the fixing commit | — | Decided Oct 26 |
| Token caps | About the 95th percentile of measured sizes | Oct 25 | Decided Nov 30 (L1 2,000, L2 6,000, L3 15,000; frozen in `prereg-v1`) |
| Money cap | Cheapest of the 3 budget options that still covers RQ1–RQ3 | Oct 25 | Decided Nov 2 ($10) |
| Models | 2 detectors from different families; 2–3 generators; fits the cap | Oct 25 | Decided Nov 2 (cheap model after Kaggle pilot) |
| Confidence signal for escalation | 3-run agreement, same as the study | Oct 25 | Open |
| Embedding model for D3 | Best same-CWE top-3 hit rate on dev | Nov 8 | Open |
| Start plan B labels? | Only if no AI labels exist by Nov 15 | Nov 15 | Open |
| τ, λ, P-Origin, test size | Tuned on dev only | Nov 29 | Open |
| Run RQ4? | Only if money remains after Sprint 9 | Dec 13 | Open |
| What goes in `policy.yaml` | Best accuracy at equal budget; confidence-only if origin doesn't help | Dec 27 | Open |

## Entries

### 2026-10-17 · Repo and environment setup

- Created `main` from `contextTool` (no `main` existed) and the `p5` working branch.
- CI now runs on every branch and installs the `exp` and `analysis` extras; `rag` is
  left out of CI because it pulls torch.
- P5 dependencies are optional extras in `pyproject.toml` (`exp`, `rag`, `analysis`,
  or `p5` for all three). numpy and scipy keep lower bounds that still resolve on
  Python 3.11 (numpy 2.5 and scipy 1.18 dropped 3.11). Exact versions get frozen in
  the replication lockfile (Phase 7).
- Local dev uses Python 3.12 in `.venv`.

### 2026-10-26 · Gate 1 data source: SecRepoBench, PrimeVul pairs as fallback

- The corpus is SecRepoBench (318 tasks, 27 C/C++ repos). Each task records its repo,
  commit, target function and CWE, which map directly onto `slots.csv`.
- Fallback: PrimeVul's paired functions (pre-fix and post-fix), used only if
  SecRepoBench's format turns out to be unusable for `scripts/make_slots.py`. A switch
  gets its own entry here.
- Human-version labels come from construction: pre-fix = vulnerable, post-fix = safe.
- Source file pinned: Hugging Face `ai-sec-lab/SecRepoBench`, revision
  `ee16f4324e13bccfc84482dd9689a3190d016833`,
  `data/code_completion-00000-of-00001.parquet` (318 rows, 27 repos), sha256
  `f84953e29cb607e439aa7e7b8ca002c5e7b6ecf46a9315054887e1c3696ec0b1`. Stored
  (git-ignored) at `data/raw/secrepobench/code_completion.parquet`.
- Lives in: `scripts/make_slots.py` → `data/slots.csv`.

### 2026-10-26 · Dev/test split: repo is dev if hash(repo name) mod 5 = 0

- Split by repo, not by function, so functions from one repo never sit on both sides.
  Expect about 20% of repos in dev.
- Repo names are normalised to lowercase `owner/name` (e.g. `imagemagick/imagemagick`).
  The same normalised form is written to the `repo` column of `slots.csv` and
  `split.csv`, so the two files always join exactly. Rule for SecRepoBench's
  `repo_addr`: drop the host, a trailing `/` and `.git`; owner and name are the last
  two path segments (`git://git.code.sf.net/p/matio/matio` → `matio/matio`); a
  single segment is used as both (`git.ffmpeg.org/ffmpeg.git` → `ffmpeg/ffmpeg`).
  Code: `exp/corpus.py` `normalize_repo()`; both scripts must import it.
- The hash is pinned so the split is reproducible: SHA-256 of the normalised repo name
  as UTF-8, read as an integer —
  `int(hashlib.sha256(repo.encode("utf-8")).hexdigest(), 16) % 5 == 0` → dev, else test.
  Python's built-in `hash()` is not used because it is randomised per process.
- All tuning (prompts, caps, τ, λ, P-Origin) uses dev only; test is not looked at
  until the Phase 6 values are committed.
- Lives in: `data/split.csv` (`repo`, `split`). **Frozen once tuning starts:** after
  that, the file is never regenerated or edited, even if the rule or the repo list
  changes. Repos added later get a new entry here before they are used.
  Mechanism: set `split.frozen: true` in `config/experiment.yaml` and
  `scripts/make_split.py` refuses to rewrite the file.
- First result (2026-10-26, not frozen yet): 8 of 27 repos in dev (29.6%), 126 of 318
  slots (39.6%). Dev: blosc/c-blosc2, ffmpeg/ffmpeg, file/file, gnome/libxml2,
  imagemagick/imagemagick (50 slots), libredwg/libredwg, mm2/little-cms, php/php-src.
  split.csv sha256 `021a5833b249710e0e0e6fa1826f337aa96caab25bf13cee86e2dfe2ee45c719`.
  Above the ~20% target. **Kept as is (2026-10-26):** the rule was fixed before the
  result was seen; changing it to hit a share would be tuning by outcome. Test keeps
  192 slots, enough for the 150-slot candidate size. Freezes when tuning starts.

### 2026-10-26 · Duplicate rule: which copy to keep when two exist

- If two copies of something exist (corpus, split, labels, resolver, `choose_start`,
  or any other piece), keep the one that:
  1. runs on real data,
  2. passes tests, and
  3. matches the data model (`docs/data-model.md`).
- The paper and the tool use only the kept copy. Each time the rule is applied, add an
  entry here naming both copies, which one was kept, and why.

### 2026-10-26 · Grid row and input file formats

Formats defined in docs/data-model.md. After the first real run, fields can be added but not renamed or removed.

### 2026-10-26 · One `choose_start`, default all-L1 (duplicate rule applied)

- Three copies existed: `PolicyConfig.choose_level` in `policy.py` (reads `policy.yaml`,
  CWE overrides; used by `scan`), `choose_start` in `runner.py` (own `DEFAULT_POLICY`
  dict, human→L1, ai→L2), and the stub in `interfaces.py` (always L1).
- Kept: `PolicyConfig.choose_level`. It is the only one that reads the real policy
  file and CWE overrides, and the CLI already uses it. `runner.choose_start` and
  `interfaces.choose_start` now delegate to it with unchanged signatures;
  `runner.DEFAULT_POLICY` is removed.
- Default is now all-L1 (confidence-only). Sending AI code to L2 by default assumed
  an answer to RQ3 before the study gives one. Origin-aware start levels come only
  from a `policy.yaml` exported in Phase 8.
- P4's tests that expected AI→L2 by default now expect L1; tests of policy plumbing
  use an explicit origin-aware policy instead of the default.

### 2026-10-26 · AI versions get their own call graph for L3

- Bug found in `CorpusResolver` (#7): L3 took callers/callees from a CallGraph built
  over the original repo, which never sees an AI body. An AI body with a different
  line count was not found, so its L3 silently fell back to L2. One with the same line
  count was found, and got the human version's callees.
  Either way L3 was wrong for AI code only, which biases the origin × level comparison.
- Fix: `CorpusResolver.graphs_for(version_id, index, graph)`. AI versions get a copy
  of the repo index with only their file's symbols swapped, and a CallGraph rebuilt
  from it (cached per version). Human versions get the repo's own index and graph,
  after a check that the target is in the graph with the same text (catches an index
  built at the wrong commit). The runner must pass these to `build_context`.
- P4's index, call graph and builders are unchanged.
- Cost to measure in the Phase 2 token pilot: one full CallGraph build per AI
  version. If too slow on large repos, rebuild only edges touching the swapped file.

### 2026-10-26 · `version_id` format, `code_path` meaning, AI base commit

- `slot_id` = `srb-<SecRepoBench task id>`: one target function. The 318 task ids are
  unique and numeric. `version_id` = `<slot_id>.<variant>`, with variants
  `human-pre`, `human-post` and `ai-<gen>`, where `<gen>` is a generator key from
  `config/experiment.yaml`. Allowed characters: lowercase letters, digits, `-`,
  plus one `.` separator.
  - Reason: safe as a file name (no `:` or `/`, which matters on Windows); splits into
    slot and variant with one `split(".")`; built only from the source id, so stable;
    the `srb-` prefix leaves room for LLMVul rows (`llmvul-...`).
- `code_path` = path under `data/` to the version's function body:
  `bodies/<slot_id>/<variant>.c`. The source file comes from `repo` + `commit` +
  `file` in the clone under `paths.repos`, so `code_path` only has to locate the body.
  Human bodies are stored too (uniform rows; F7 copy check reads bodies directly;
  `make_slots.py` can check that a re-extracted body matches the stored one).
- AI bodies are swapped into the **fixing commit**, the same base as `human-post`.
  - Reason: SecRepoBench evaluates completions with the project at the fixing commit
    and uses the parent only to confirm the crash ("revert the project to the fixing
    commit state"), so plan B labels can reuse their setup. Each task's fix modifies
    only one function, so the fixing and parent repos differ only in the target
    function; the base choice does not change the surrounding context.
  - Source: SecRepoBench paper, arXiv 2504.21205v3.
  - First proposal was the parent commit; changed after checking the paper.
- Size: 318 slots, 636 commits (no two tasks share a fixing commit), 171 distinct
  files. With 2–3 generators, that is 1,272–1,590 versions.

### 2026-11-02 · Models, providers and money cap (open-weight only)

- **Rule:** open-weight models only, free tiers + self-hosting, so the study is reproducible
  and costs at most $10. Exact IDs copied from each provider's console on 2026-11-02.

| Role | Model ID | Provider | Free limit seen on Nov 2 |
| --- | --- | --- | --- |
| Generator g1 | `qwen/qwen3.8-27b` | Groq | 30 RPM, 1k req/day, 8k TPM, 200k tokens/day |
| Generator g2 | `models/gemma-4-31b-it` | Google AI Studio (own free key) | 30 RPM, 16k tokens/min, 14,400 req/day |
| Strong detector | `nvidia/nemotron-3-ultra-550b-a55b:free` (provisional) | OpenRouter | same; 1M context |
| Cheap detector | `Qwen/Qwen2.5-Coder-14B-Instruct-AWQ` | vLLM on Kaggle 2× T4 | 30 GPU h/week, no token cap |

- **Why not Groq for the strong detector:** Groq's free tier allows 8k tokens per minute,
  and a request larger than that is refused. L3 contexts are capped at 15k tokens, so L3
  cannot run on Groq at all, and 200k tokens/day would need ~28 days for ~5.6M tokens.
  Groq is used for g1 (≈7k tokens per call) and for L1/L2 smoke tests only.
- **Why not Cerebras now:** API keys need a card on file before they work. Deferred; it
  stays the backup home for the strong detector (gpt-oss-120b) if OpenRouter fails.
- **Strong detector, option B chosen provisionally:** Nemotron 3 Ultra on OpenRouter with a
  one-time $10 top-up (1,000 req/day). A strong-detector run is ~900 calls, about one day.
  Option A (gpt-oss-120b on Cerebras) is a one-line config change if the team prefers it.
- **Families (for RQ4):** generators Qwen (g1) and Gemma (g2); detectors Qwen coder (cheap)
  and NVIDIA Nemotron (strong). Same-family pair: g1 × cheap. Cross-family: everything else.
- **Risks:** free OpenRouter models can be renamed or removed → generate all AI versions
  early and freeze them; record `provider`, `model_id` and date in every grid row.
  Free providers may log prompts → acceptable, all inputs are public CVE code.
- Money cap: `money_cap_usd: 10`. Removed `anthropic` and `google-genai` from the `exp` extras.
- Where it lives: `config/experiment.yaml` (`detectors`, `generators`, `providers`),
  `.env.example`, `docs/setup-models.md`.

**Smoke test, 2026-11-02 (`scripts/smoke_models.py --big`):**
- Nemotron 3 Ultra (OpenRouter) and Qwen 3.8 27B (Groq): OK.
- Groq refused an L3-size prompt: HTTP 413 "Request too large … TPM: Limit 8000,
  Requested 14400". Confirms: no L3 on Groq's free tier.
- `google/gemma-4-31b-it:free` returned HTTP 429 "temporarily rate-limited upstream"
  (Google AI Studio) on every retry → g2 switched to `google/gemma-4-26b-a4b-it:free`
  (same Gemma family, so the RQ4 family pairs are unchanged). If both stay busy, plug a
  free Google AI Studio key into OpenRouter (Settings → Integrations) or call it directly.
- The college Wi-Fi inspects HTTPS (certificate errors even with `truststore`); the test
  passed on a personal network. Run API jobs off campus or on Kaggle.
- The 26B free model on OpenRouter was also rate-limited upstream. Final for g2: **Gemma 4
  31B called directly on Google AI Studio with our own free key** (no card). Free limits
  seen Nov 2: 30 RPM, 16k tokens/min, 14,400 req/day; at ~7k tokens per generation that is
  ~2 calls/min, so 150 generations take ~75 minutes. Fastest of the three free providers.

### 2026-11-02 · Cheap detector: Qwen2.5-Coder-14B-Instruct-AWQ on Kaggle 2× T4 (vLLM pilot)

- **Setup that works:** Kaggle GPU T4 x2, vLLM 0.33.0, torch 2.14.0+cu130, torchvision
  0.29.0+cu130. `torchaudio` must be uninstalled (Kaggle's copy is built for CUDA 12.8 and
  breaks the `transformers` import). Serve args: `--dtype half --tensor-parallel-size 2
  --max-model-len 16384 --gpu-memory-utilization 0.90`. Server start incl. download: 290 s.
  Notebook: `notebooks/kaggle_vllm_pilot.ipynb`.
- **Measured (synthetic L3-size prompt, 16,185 Qwen tokens, max 200 output tokens):**

| Requests in parallel | Prompts | p50 latency | Max latency | Input throughput |
| --- | --- | --- | --- | --- |
| 1 | 5 | 11.5 s | 14.1 s | 1,577 tok/s |
| 4 | 20 | 7.8 s | 37.0 s | 3,725 tok/s |

  GPU memory: 13.8 / 15.4 GB per card (vLLM pre-allocates 90%).
- **Budget:** the cheap detector's ~17M input tokens take ~1.3 GPU-hours at 4-way
  concurrency (~3 h one at a time), plus ~5 min start-up per session; well inside 30 GPU
  h/week. k=3 at all levels is affordable. Runner should send 4 requests in parallel.
- **Token-count risk:** the prompt measured 16,185 tokens with Qwen's tokenizer, while
  L3 caps are counted with `cl100k_base`. A real L3 context near 15k (cl100k) may exceed
  the 16,384 server limit. Re-count caps with the Qwen tokenizer in the Phase 2 token pilot;
  if needed raise `--max-model-len` to 20,480 (4×16k fitted in memory).
- **Quality note (one sample, not evidence):** without the d2_v1 prompt and with 450 filler
  helpers, the model answered "not vulnerable, confidence 1.0" for an obvious `strcpy`
  overflow. Judge quality only in the dev pilot with the real prompt.
- **Families (RQ4):** cheap detector Qwen, same family as generator g1 (Qwen 3.8 27B).


### 2026-11-30 · D2 prompt as a versioned file; detector temperature fixed at 0.7 (P5-01)

- **Prompt file:** the D2 prompt now lives in `src/originscan/exp/prompts/d2_v1.txt`
  (a `=== system ===` and a `=== user ===` section; the user section has `{context}` once).
  The text is byte-for-byte the prompt that was inline in `exp/llm.py`, so it keeps the name
  `d2_v1`. `PROMPT_VERSION` names the file and is part of every cache key and grid row.
- **Rule:** a released prompt file is never edited. A change goes into a new file
  (`d2_v2.txt`) with `PROMPT_VERSION` bumped. A test pins the sha256 of `d2_v1.txt` so an
  accidental edit fails CI. Line endings are normalised to LF on load, so a Windows CRLF
  checkout gives the same prompt and the same cache keys.
- **Detector temperature: 0.7**, the same for every detector, level and run
  (`temperature.detector` in `config/experiment.yaml`).
  - Not `null`: that left each provider to use its own default (vLLM takes the model's
    generation config, most APIs use 1.0), so the setting was not fixed or recorded.
  - Not 0: confidence is 3-run agreement (`runs_per_call: 3`). With greedy decoding the
    three runs are near-identical, so agreement would be ~3/3 everywhere and carry no
    signal. A temperature above 0 lets the runs disagree when the model is unsure.
  - 0.7 is Qwen's recommended sampling temperature for the cheap detector, and a
    common middle value for the strong detector. Other sampling settings (top_p, top_k)
    stay at provider defaults and are not tuned.
- **Effect:** replies cached with the old `null` temperature are not reused, because
  temperature is part of the cache key. Nothing in the grid used them.
- Generator temperature stays `null` until `exp/generate.py` (P5-08).

### 2026-11-30 · Runner and results grid: `exp/run.py` (P5-03)

- **One command:** `python -m originscan.exp.run --detector cheap` reads `slots.csv` and
  `split.csv` and writes `data/grid/<run_id>.parquet` plus `<run_id>.manifest.json`.
  `--detector fake` is a dry run with P4's `FakeDetector` (no API calls). Filters:
  `--levels`, `--runs`, `--variants`, `--split`, `--limit`, `--workers`.
- **Not a wrapper of P4's `run_experiment`:** it takes one index and call graph for every
  slot, but the grid spans many repos and two commits per slot. The runner calls
  `build_context` itself with the same arguments (`resolver=CorpusResolver`, `caps=`,
  `counter=`, `index=`/`graph=` from `graphs_for`). P4's code is unchanged.
- **Repos:** the clone is `data/repos/<owner>__<name>/` (P2-02). Each commit is checked out
  as a detached git worktree `data/repos/<owner>__<name>@<sha12>/`, so human-pre (parent
  commit) and human-post / AI (fixing commit) each get their own tree and L3 index. The
  runner checks the worktree's HEAD before using it.
- **Context is built once per (version, level)** and sent to every detector k times. Runs
  are numbered 1..k. Calls run in a thread pool; the default is
  `detectors.<role>.serve.concurrency` (4 for the cheap detector, per the Nov 2 pilot).
  The per-provider throttle in `exp/llm.py` now holds a lock so threads share it safely.
- **Resume:** rerun with the same `--run-id`. Rows with status `ok`, `parse_error` or
  `too_large` are kept; `error` and `context_error` rows are retried. A retry reads the
  reply cache first, so a call that already succeeded is not paid for again. Adding slots
  to `slots.csv` and resuming adds only their calls.
- **One grid = one config:** the manifest stores a config hash (SHA-256 of the parsed
  `experiment.yaml` plus detectors, levels, k and tokenizer). Resuming a run id with a
  different hash is refused; start a new run id instead.
- **Failures are rows:** a context that cannot be built (clone missing, function not
  found) gives `status=context_error` rows with empty predictions, and the error text goes
  in the manifest. A daily-quota error stops the run cleanly: the grid is saved, the
  manifest says `stopped` and why, and the exit code is 1.
- **Grid file:** fixed Arrow schema (so an all-null column keeps its type), rows sorted by
  (version_id, detector, level, run), written atomically every 25 new rows and at the end.
- **Manifest:** run id, git commit (with `-dirty` if tracked files changed), config hash,
  per-detector model ID, provider, prompt version and temperature, caps, tokenizer,
  levels, k, `seed: null` (sampling is not seeded; k runs at a fixed temperature instead),
  workers, SHA-256 of `slots.csv` and `split.csv`, row counts, statuses, errors.
- **Cost:** `cost_usd` is 0 for every current model (all free tiers). `run_grid(prices=)`
  takes USD per 1M tokens if a paid model is added; the budget guard is still to do.
- `slots.csv` is now read and checked by `corpus.read_slots` (column order, `version_id`
  format, origin/generator/variant agree, normalised repo, full 40-character SHA).

### 2026-11-30 · Demo slots, clones and slots.csv done by P5 as stand-ins (P2-01, P2-02, P5-02)

- **Why P5 did P2's tasks:** P5-04 (mini grid, Dec 2) needs them, and the plan's rule is
  that P5 never waits; a stand-in that is replaced if P2's own files appear. If P2 later
  ships a different list, this rule decides which one is used and the swap is logged here.
- **P2-01 rule** (`scripts/pick_demo_slots.py`): dev split; only the four small dev repos
  file/file, mm2/little-cms, blosc/c-blosc2, libredwg/libredwg; known CWE; body ≤ 160
  lines; greedy round-robin over the repos taking the least-used CWE first, then an unused
  function, then the smallest task id. Excluded: 910 and 43601 (`cmsReadTag`), because
  Little-CMS declares it `void* CMSEXPORT cmsReadTag(...)` and P4's parser does not see the
  function, so neither its body nor its context can be built. Reported to P4 (P4-06).
- **The 10 slots:** 42227, 1065, 26171, 59523, 50833, 59438, 31705, 49386, 2242, 34259.
  4 repos; CWEs 122 ×3, 457 ×2, 120, 476, 416, 590, 1284.
- **P2-02** (`scripts/clone_demo_repos.py`): partial clones (`--filter=blob:none`) under
  `data/repos/<owner>__<name>/`; the parent is the fixing commit's first parent; both are
  checked out as worktrees `<owner>__<name>@<sha12>` (the layout `exp/run.py` uses).
  Writes `data/demo_commits.csv`.
- **P5-02** (`scripts/make_slots.py`): 20 human rows (pre = parent, post = fixing) and
  bodies `data/bodies/<slot_id>/human-{pre,post}.c` (the `{...}` block, via the new
  `corpus.extract_body`). Existing AI rows are kept. Every pre body differs from its post
  body. CWE family is a coarse map (memory, lifetime, init, null, integer, other).
- **Dry run** (`--detector fake`, all levels, k = 3): 180/180 rows, 0 context errors.

### 2026-11-30 · L3 token check with Qwen's tokenizer: max-model-len 20,480, max_tokens 1,024 (P4-04)

- **Measured** (`scripts/token_check.py`, 20 demo versions, full prompt with the chat
  template, Qwen2.5-Coder tokenizer):

| Level | cl100k p50 / p95 / max | Qwen prompt p50 / p95 / max |
| --- | --- | --- |
| L1 | 954 / 1,682 / 1,682 | 1,136 / 1,879 / 1,879 |
| L2 | 1,092 / 3,500 / 3,502 | 1,296 / 3,729 / 3,731 |
| L3 | 9,181 / 14,978 / 14,987 | 9,530 / 15,376 / 15,385 |

- vLLM rejects a request when prompt + `max_tokens` > `--max-model-len`. With 16,384 and
  the default `max_tokens` 2,048, a prompt must be ≤ 14,336: **2 of 20 L3 prompts did not
  fit** (srb-59523, libredwg). Qwen/cl100k on L3 is 1.04 median but up to 1.37, so a full
  corpus L3 near the 15k cap could reach ~20.5k Qwen tokens.
- **Decision:** keep the L3 cap (15,000 cl100k) and raise `--max-model-len` to **20,480**
  (the Nov 2 pilot noted it fits in 2× T4 memory); set the cheap detector's `max_tokens`
  to **1,024** (the reply is one JSON object; the Nov 2 pilot used 200). Prompt room is now
  19,456 tokens = 1.30 × the L3 cap. Re-check: **0/20 over**.
- **To do on Kaggle:** start vLLM with `--max-model-len 20480` and confirm it loads; if it
  does not, fall back to 18,432 (still fits every demo prompt: max 15,385 + 1,024).
- P4 owns P4-04; P4 to confirm or change this.

### 2026-11-30 · Parser: export macros no longer become the function name (P4-06)

- **Bug:** in `void* CMSEXPORT cmsReadTag(...)` tree-sitter parses the unknown macro as an
  `ERROR` node inside the `pointer_declarator`, and `_find_identifier` took the first
  identifier it met, so the function was named `CMSEXPORT`. Target lookup failed
  (srb-910 and 43601 were excluded from the demo for this), and the function was missing
  from L2/L3 callers and callees under its real name.
- **Fix** (`context/parser.py`): for pointer, reference and parenthesized declarators,
  follow the `declarator` field first and skip `ERROR` children. Plain declarations are
  unchanged.
- **Effect:** in Little-CMS, file and c-blosc2 at the demo commits, 21 of 4,635 functions
  now get their real name; Little-CMS has none left misnamed. srb-910 builds L1–L3 at both
  commits. The demo list and the token check are unchanged (0/20 over).
- **Not fixed (vendored code in c-blosc2):** a macro *before* the return type in some
  zstd/xxhash files (`MEM_STATIC ZSTD_cpuid_t ZSTD_cpuid(void)`) makes tree-sitter recover
  the whole declaration differently. None of our target functions are affected.

### 2026-11-30 · Real detector in `originscan scan`: k-run agreement (P5-06)

- `originscan scan --detector llm [--detector-role cheap|strong] [--runs k]
  [--experiment-config path]`. The default stays `--detector fake`, so CI and the
  GitHub Action are unchanged until P4-02 switches them.
- **One Finding from k calls** (`exp/agreement.py`, `AgreementDetector`):
  verdict = majority of the runs that answered; a tie is `True` (a scanner flags a split
  decision for review rather than dropping it); **confidence = runs agreeing ÷ k**, with
  failed or unparsable runs counted as not agreeing; CWE and line = most common among the
  majority; tokens = sum over the k calls.
- With k = 3 and the policy's τ = 0.7, only 3/3 agreement stops the escalation; a 2/1
  split moves to the next level. This is P-Conf from the study, now in the tool.
- The k calls always use runs 1..k, whatever the escalation step, so `scan` and the
  results grid share the reply cache: a function already in the grid is free to scan.
- `prepare_runtime()` in `exp/llm.py` loads `.env` (existing variables win) and uses the
  OS certificate store via `truststore`; both `scan --detector llm` and `exp.run` call it.
- Setup errors (no API key, no config, `exp` extras missing) exit with code 2 and a
  message; a daily-quota stop during a scan is reported as a scan error for that function.

### 2026-11-30 · Pilot results table and label join (P5-05)

- `analysis/join_labels.py`: labels joined to the grid by `version_id`, never stored in
  it. Human versions by construction (`human-pre` vulnerable with the slot CWE,
  `human-post` safe); AI versions from `data/labels.csv`, else
  `data/labels_provisional.csv`. Unlabelled versions are listed, not guessed.
- `analysis/pilot_table.py --grid <run>.parquet` writes `analysis/out/pilot_table.md`
  and `.csv`: one row per detector × level (× origin when the grid has AI versions) with
  versions, calls, accuracy, recall, specificity, agreement, unanimous share, mean
  context tokens, mean input tokens per call, failed calls.
- Scoring is the pre-registration's: prediction = majority of the k runs (a tie is
  "vulnerable", as in `scan`); a version with no parsed answer counts as incorrect;
  agreement = runs agreeing with the majority ÷ k. The file notes the run id, git commit,
  config hash, models and prompt, and says so loudly if the grid is the fake detector.
- The slide numbers come from these files only (P1-02).

### 2026-11-30 · Pre-registration v1 frozen (P1-01)

- `paper/preregistration.md` is frozen by the git tag `prereg-v1`, before any real detector
  has run on a study slot (only the fake-detector dry run and two Nov 2 smoke-test replies
  on a toy function exist).
- P1 owns the pre-registration but was not available before the mini run (P5-04); P5 froze
  it at the project owner's request. The three open items were adopted as first proposed:
  Δ_eq ±5 points (F1, TOST), Δ_H3 2 points (H3 non-inferiority), "good enough" = within 2
  points of the best level (F6), and the Gate 2 rule (gain difference ≥ 5 points and the
  80% bootstrap interval excludes 0).
- Any later change, including by P1, is a deviation: logged here and reported in the paper.
- Serving settings (vLLM max-model-len, output-token caps, reasoning effort, retries,
  concurrency) are not frozen; changes to them are logged here.

### 2026-11-30 · Mini grid on Kaggle: first real detector run (P5-04, P5-07)

- **Run** `mini-20261130`: OriginScan `5abf2cb`, config `541d437edad3`, slots sha256
  `f2827179…` (same as the local `data/slots.csv`). Started 15:51 UTC, after the
  `prereg-v1` tag (14:27 UTC). 20 human versions (10 slots × pre/post, all dev) × L1–L3 ×
  k = 3 = **180/180 calls, 180 ok, 180 parsed, 0 over the limit**. Cheap detector
  `Qwen/Qwen2.5-Coder-14B-Instruct-AWQ`, prompt `d2_v1`, temperature 0.7, vLLM on 2× T4
  (tensor parallel 2), 16.6 min, $0.
- **vLLM `--max-model-len 20480` loads on 2× T4** (the P4-04 to-do above). FlashAttention 2
  is unavailable on T4 (compute 7.5); vLLM falls back without error.
- **Measured token sizes (P5-07):**

| Level | context p50 | context p95 | context max | prompt in p50 | prompt in p95 |
| --- | --- | --- | --- | --- | --- |
| L1 | 952 | 1,682 | 1,682 | 1,134 | 1,879 |
| L2 | 1,092 | 3,500 | 3,502 | 1,296 | 3,729 |
| L3 | 9,221 | 14,989 | 14,998 | 9,572 | 15,390 |

  `context` = `build_context` tokens (cl100k_base); `prompt in` = input tokens vLLM
  reported (Qwen tokenizer, chat template included). L1 and L2 sit well under their caps;
  **L3 is cap-bound** (p95 at 15,000), so L3 is truncated for the larger repos. The caps
  are frozen in `prereg-v1` and stay as they are.
- **Pilot table** (`analysis/pilot_table.py`, human versions only):

| Level | accuracy | recall | specificity | agreement | unanimous |
| --- | --- | --- | --- | --- | --- |
| L1 | 40% | 10% | 70% | 93% | 80% |
| L2 | 50% | 10% | 90% | 97% | 90% |
| L3 | 50% | 10% | 90% | 97% | 90% |

- **Reading:** the cheap detector answers "safe" in 157 of 180 calls. At the majority
  vote no slot is called vulnerable before the fix and safe after it; the one slot ever
  flagged (srb-59523) is flagged on both pre and post. Accuracy equals the all-"safe"
  baseline (50%), and more context (L3 ≈ 7× L1 tokens) changes nothing. High agreement
  means the model is consistent, not correct. n = 10 per class, so every number moves 10
  points per version; this is a pipeline check, not a result.
- **Not changed:** prompt, temperature, k and caps are frozen in `prereg-v1`. Any change
  prompted by this table (e.g. a prompt that counters the "safe" bias) is a deviation and
  is logged here first; the slots are dev, so looking at them is allowed.
- Files: grid and manifest in `data/grid/` (not committed), table in `analysis/out/`.
  Parse warnings for `cmsxform.c` (Little-CMS macros) during context building are
  tree-sitter recovery, not failures; all srb-50833 calls are ok.

### 2026-11-30 · Two scan bugs found on the demo PR: L3 path lookup and JSON escapes (P4-02)

Found with the new failed-run warnings (#32) after re-running the bot on OriginScanDemo
PR #1.

- **L3 added nothing in `scan`.** The call graph keys functions by repo-relative path
  (`kv_trim@src/kv.c:12-25`); `scan` builds slot ids from absolute paths, so the L3 lookup
  missed and L3 = L2 for every function. The PR comment said "L1 → L2 → L3" but the
  detector saw the same code each time. **Fix** (`context/builders.py`): when the id is not
  in the graph, retry with the path relative to the index root. On the demo, `kv_trim` L3
  goes from 155 to 578 tokens (its callers); `kv_unescape` has no callers yet, so its L3
  stays the function alone.
- **Study not affected:** the grid uses `CorpusResolver`, whose ids already match (mini grid
  L3 ≈ 7× L1 tokens).
- **Replies lost to invalid JSON escapes.** A reply explaining C code wrote `'\x'` inside
  the JSON `reason` string; strict `json.loads` rejected it and the whole verdict counted as
  `parse_error` (1 of 3 runs for `kv_unescape` at every level). **Fix**
  (`exp/llm.py`): on a decode error, retry once with invalid backslash escapes kept
  literally. Valid escapes are untouched.
- **Pre-registration:** the parser is how a reply is read, not what is asked or how it is
  scored (a parsed verdict still counts; a failed one is still incorrect), so this is not a
  deviation. Effect on the mini grid: none (180/180 already parsed).
