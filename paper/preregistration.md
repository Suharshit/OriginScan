# OriginScan — Pre-registration v1

> **Status: v1, frozen on 2026-11-30 by the git tag `prereg-v1`.** Prepared by P5 from the
> Team Brief and the Team Tasks doc. P1 (owner of the pre-registration) was not available
> before the mini run, so P5 froze it at the project owner's request, with the margins and
> the Gate 2 rule adopted as first proposed. P1 may still review it: any change after the
> tag is a deviation, logged in `docs/decisions.md` with its reason and reported in the paper.
>
> **What exists at the time of freezing:** the demo slots, the clones, `slots.csv`, one
> pipeline dry run with a *fake* detector (`FakeDetector`, a hash of the input text), and two
> smoke-test replies on a toy function (Nov 2, not a study slot). No real detector has been
> run on any study slot, so no result can have shaped this plan. The bot demo repository
> (tinykv) is not study data.

## 1. Design in one paragraph

Each **slot** is one SecRepoBench task: one target C/C++ function in a real repo. A slot
has a human version before the fix (`human-pre`, vulnerable), after the fix
(`human-post`, safe) and AI versions written by generators g1 (Qwen) and g2 (Gemma),
swapped into the same file at the fixing commit. So human and AI code sit in the same
place, and any difference comes from who wrote it. Every detector sees every version at
three context levels (L1 function, L2 file, L3 repo slice) **k = 3** times at a fixed
temperature (0.7). All analysis runs offline from that one grid
(`data/grid/<run_id>.parquet`). Labels are joined afterwards by `version_id`.

- **Split:** a repo is `dev` if SHA-256(owner/name) mod 5 = 0, otherwise `test`
  (decision 2026-10-26). All tuning uses dev only. Test is run once, after tuning is
  committed.
- **Detectors:** D2 cheap (Qwen2.5-Coder-14B-AWQ, vLLM), D2 strong (Nemotron 3 Ultra,
  OpenRouter), D3 RAG, and D1 static tools. Prompt `d2_v1`.
- **Unit of analysis:** one version × detector × level. Its prediction is the majority
  verdict of the k = 3 runs. Its **agreement** is how many runs gave that verdict (2 or 3).
- **Correct** = the majority verdict equals `label_vulnerable`. Primary metric: accuracy.
  Also reported: recall on vulnerable versions, false-positive rate on safe versions.
- **Cost** = input + output tokens actually used.

## 2. Research questions and hypotheses

| RQ | Question | Hypothesis |
| --- | --- | --- |
| RQ1 Origin | For the same task in the same place, do detectors do better or worse on AI code than on human code? Do bug types differ? | **H1:** for at least one detector, correctness depends on origin (AI vs human). |
| RQ2 Context | As context grows L1 → L2 → L3, how do accuracy and cost change, and is that different for AI code? | **H2 (central):** the benefit of extra context differs between AI and human code (origin × level interaction). |
| RQ3 Policy | At the same token budget, does an origin-aware escalation rule beat a confidence-only rule? What if origin labels are sometimes wrong? | **H3:** at equal budget, origin + confidence escalation is at least as accurate as confidence alone. Tested as primary only if H2 holds. |
| RQ4 (optional) | Do detectors miss more bugs in code from their own model family? | **H4:** recall is lower on same-family code (g1 × cheap detector) than cross-family. Run only if budget remains. |

No direction is predicted for H1 or H2: AI code may need less context (simpler, more
templated) or more (it may ignore project rules such as a custom sanitiser). Either
direction, or no difference, is reported.

## 3. Tests

Significance level α = 0.05, two-sided unless stated. 95% confidence intervals come from a
**cluster bootstrap over slots** (10,000 resamples, seed 20261130) unless stated.

| Hypothesis | Test | Data |
| --- | --- | --- |
| H1 | Per detector, **McNemar** on paired correctness: each AI version against the human version of the same slot with the same label. Holm correction across detectors. Also mixed-effects logistic regression `correct ~ origin + level + (1|slot) + (1|repo)`. | Test split, each level, then pooled |
| H2 | Mixed-effects logistic regression `correct ~ origin × level + (1|slot) + (1|repo)` per detector; H2 is supported if the **origin × level** term is significant (likelihood-ratio test). Holm across detectors. | Test split |
| H3 | Policy simulator on the test grid: P-Origin+Conf against P-Conf at matched mean tokens per version. One-sided **non-inferiority**: the lower 95% bootstrap bound of (accuracy difference) > −Δ_H3. | Test split; τ, λ and start levels fixed from dev |
| H4 | Mixed-effects logistic regression on vulnerable versions: `detected ~ same_family + (1|slot)`. | Test split, AI versions |

- **Noisy origin (RQ3):** repeat the H3 comparison with 10%, 20% and 30% of origin labels
  flipped at random (100 draws each, seeds fixed); report the accuracy curve.
- **Multiple comparisons:** Holm within each hypothesis family (across detectors). H1–H4
  are separate families.
- **If a mixed model does not converge:** drop the `(1|repo)` term, then fall back to
  conditional logistic regression on slots. Report which one was used.

### Margins (fixed in v1)

| Margin | Value | Used for |
| --- | --- | --- |
| Δ_eq (equivalence of AI vs human accuracy) | ±5 percentage points | F1 (TOST) |
| Δ_H3 (non-inferiority of origin-aware policy) | 2 percentage points | H3 |
| "Good enough" level | within 2 points of the best level's accuracy | F6 |

## 4. Fallback analyses (run whatever H1/H2 show)

| ID | Question | Method |
| --- | --- | --- |
| F1 | Are detectors *equally* good on AI and human code? | TOST with margin Δ_eq on paired accuracy difference |
| F2 | Does more context flip individual answers even when average accuracy is flat? | Share of versions whose majority verdict changes L1→L2 and L2→L3, by origin; McNemar on flips |
| F3 | Is confidence equally trustworthy for AI and human code? | Calibration of agreement (2/3 vs 3/3) against correctness by origin; Brier score; ECE with 2 bins |
| F4 | Right for the right reason? | Among correct "vulnerable" verdicts: CWE match (same CWE or same family) and line within ±3 lines, by origin |
| F5 | How consistent is a detector run to run? | Share of 3/3 agreement by origin and level |
| F6 | What is the cheapest good-enough level? | Lowest level within the "good enough" margin, by origin |
| F7 | Did AI models copy the human code? | Similarity of each AI body to `human-post` and `human-pre` (P2-07); results reported with and without near-copies (threshold set by P2 before labels are joined) |

## 5. Tuning on dev (Gate 2) and what is frozen

- On dev only: agreement threshold τ, cost weight λ (score = accuracy − λ × tokens ÷
  tokens of always-L3) and P-Origin start levels per origin. They are committed to
  `config/experiment.yaml` **before** any test-split run; the split is frozen at the same
  time (`split.frozen: true`).
- **Gate 2 rule (fixed in v1):** on the dev grid, compute the L1→L3 accuracy
  gain for AI and for human versions for each D2 detector. "Pattern seen" if, for at least
  one detector, the two gains differ by ≥ 5 percentage points **and** the 80% bootstrap
  interval of that difference excludes 0. Pattern seen → RQ3 policy stays a headline
  contribution. No pattern → lead with RQ1, RQ2 and F1–F7; RQ3 reported as a negative
  result. **Either way the main runs go ahead unchanged**; only the paper's story changes.
- Frozen with this tag: prompt `d2_v1`, detector temperature 0.7, k = 3, token caps
  (L1 2,000 / L2 6,000 / L3 15,000 cl100k tokens), the split rule, and the tests above.
  Any change after the tag is logged in `docs/decisions.md` with its reason and reported in
  the paper as a deviation.
- Not frozen: serving settings that only change how a reply is obtained, not what is asked
  or how it is scored (vLLM `--max-model-len`, output-token caps, a provider's reasoning
  effort, retries, concurrency). Changes to them are still logged in `docs/decisions.md`.

## 6. Exclusions and missing data

- A slot is excluded before any detector run if its function cannot be parsed at both
  commits (e.g. `CMSEXPORT` signatures, logged in `scripts/pick_demo_slots.py`), or if its
  repo does not build for the security tests used as AI labels. Every exclusion is listed.
- Failed calls are retried until the completeness check reports 0 gaps. A call that still
  fails (`too_large`, `parse_error`) counts as **incorrect** in the main analysis; a
  sensitivity analysis drops those rows.
- AI versions labelled "broken" (do not compile) are excluded from H1–H4 and counted.

## 7. Sample size

Set from the dev pilot by P1's power estimate (resample dev repos; candidate test sizes
150, 200, 300 slots; smallest size that shows the H2 interaction in ≥ 80% of resamples and
fits the $10 cap). The chosen size is written here before the test run.
