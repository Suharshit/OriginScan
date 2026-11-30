"""Pilot results table from the mini grid (P5-05).

One row per detector × level (× origin when the grid has more than one):

| column | meaning |
| --- | --- |
| versions | versions scored at this level |
| calls | detector calls (grid rows) |
| accuracy | share of versions whose majority verdict matches the label |
| recall | accuracy on vulnerable versions (human-pre, vulnerable AI) |
| specificity | accuracy on safe versions (human-post, safe AI) |
| agreement | mean share of the k runs that agree with the majority |
| unanimous | share of versions where all k runs agree |
| ctx_tokens | mean context size (build_context tokens) |
| in_tokens | mean input tokens per call, as the API reported |
| failed | calls with no parsed answer |

Scoring follows paper/preregistration.md: the prediction for a version is the majority
of its k runs (a tie is "vulnerable", as in ``scan``); a version with no parsed answer
counts as incorrect. Unlabelled versions are left out and counted.

    python analysis/pilot_table.py --grid data/grid/<run_id>.parquet

Writes analysis/out/pilot_table.md and analysis/out/pilot_table.csv. The numbers in the
slides come from these files only.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from join_labels import all_labels, join  # noqa: E402

KEY = ["detector", "origin", "level", "version_id"]
COLUMNS = ["detector", "origin", "level", "versions", "calls", "accuracy", "recall",
           "specificity", "agreement", "unanimous", "ctx_tokens", "in_tokens", "failed"]


def per_version(joined: pd.DataFrame) -> pd.DataFrame:
    """One row per detector × origin × level × version: majority, agreement, correct."""
    rows = []
    for key, g in joined.groupby(KEY, sort=True):
        k = len(g)
        answered = g[g.parse_ok & g.pred_vulnerable.notna()]
        yes = int(answered.pred_vulnerable.astype(bool).sum())
        no = len(answered) - yes
        label = g.label_vulnerable.iloc[0]
        if len(answered) == 0:
            pred, agree = None, 0
        else:
            pred = yes >= no
            agree = yes if pred else no
        rows.append({
            **dict(zip(KEY, key, strict=True)),
            "label": None if pd.isna(label) else bool(label),
            "pred": pred, "k": k, "agree": agree / k,
            "correct": pred is not None and not pd.isna(label) and pred == bool(label),
            "calls": k, "failed": k - len(answered),
            "ctx_tokens": g.context_tokens.mean(),
            "in_tokens": g.input_tokens.mean(),
        })
    return pd.DataFrame(rows)


def table(versions: pd.DataFrame, by_origin: bool | None = None) -> pd.DataFrame:
    v = versions[versions.label.notna()]
    if by_origin is None:
        by_origin = v.origin.nunique() > 1
    group = ["detector", "origin", "level"] if by_origin else ["detector", "level"]
    out = []
    for key, g in v.groupby(group, sort=True):
        d = dict(zip(group, key if isinstance(key, tuple) else (key,), strict=True))
        vul, safe = g[g.label == True], g[g.label == False]  # noqa: E712
        out.append({
            **d, "origin": d.get("origin", "all"),
            "versions": len(g), "calls": int(g.calls.sum()),
            "accuracy": g.correct.mean(),
            "recall": vul.correct.mean() if len(vul) else float("nan"),
            "specificity": safe.correct.mean() if len(safe) else float("nan"),
            "agreement": g.agree.mean(),
            "unanimous": (g.agree == 1.0).mean(),
            "ctx_tokens": g.ctx_tokens.mean(), "in_tokens": g.in_tokens.mean(),
            "failed": int(g.failed.sum()),
        })
    return pd.DataFrame(out, columns=COLUMNS)


def to_markdown(t: pd.DataFrame, title: str, notes: list[str]) -> str:
    pct = ("accuracy", "recall", "specificity", "agreement", "unanimous")
    lines = [f"# {title}", "", "| " + " | ".join(COLUMNS) + " |",
             "| " + " | ".join("---" for _ in COLUMNS) + " |"]
    for _, r in t.iterrows():
        cells = []
        for c in COLUMNS:
            x = r[c]
            if c in pct:
                cells.append("–" if pd.isna(x) else f"{100 * x:.1f}%")
            elif c in ("ctx_tokens", "in_tokens"):
                cells.append("–" if pd.isna(x) else f"{x:,.0f}")
            else:
                cells.append(str(x))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines + [""] + [f"- {n}" for n in notes]) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--grid", type=Path, required=True)
    ap.add_argument("--slots", type=Path, default=Path("data/slots.csv"))
    ap.add_argument("--labels", type=Path, default=Path("data/labels.csv"))
    ap.add_argument("--provisional", type=Path, default=Path("data/labels_provisional.csv"))
    ap.add_argument("--out", type=Path, default=Path("analysis/out"))
    args = ap.parse_args(argv)

    grid = pd.read_parquet(args.grid)
    versions = per_version(join(grid, all_labels(args.slots, args.labels, args.provisional)))
    t = table(versions)
    unlabelled = sorted(versions.loc[versions.label.isna(), "version_id"].unique())
    run_ids = sorted(grid.run_id.unique())
    notes = [
        f"Grid: `{args.grid.name}`, run id {', '.join(run_ids)}, "
        f"git {', '.join(sorted(grid.git_commit.unique()))}, "
        f"config {', '.join(sorted(grid.config_hash.unique()))}.",
        f"Models: {', '.join(sorted(set(grid.detector + ' = ' + grid.model_id)))}; "
        f"prompt {', '.join(sorted(grid.prompt_version.unique()))}.",
        "Prediction = majority of the k runs (tie = vulnerable); no parsed answer = "
        "incorrect. Labels: human-pre vulnerable, human-post safe (by construction).",
        f"Unlabelled versions left out: {len(unlabelled)}"
        + (f" ({', '.join(unlabelled)})" if unlabelled else "") + ".",
    ]
    if set(grid.detector) == {"fake"}:
        notes.insert(0, "**Fake detector (dry run): these numbers say nothing about "
                        "detection.**")
    args.out.mkdir(parents=True, exist_ok=True)
    t.to_csv(args.out / "pilot_table.csv", index=False)
    (args.out / "pilot_table.md").write_text(
        to_markdown(t, "Pilot results: mini grid", notes), encoding="utf-8")
    print((args.out / "pilot_table.md").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
