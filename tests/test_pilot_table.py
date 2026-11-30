"""Tests for analysis/join_labels.py and analysis/pilot_table.py (P5-05).

A tiny hand-made grid where every number in the table can be checked by hand.
"""

from __future__ import annotations

import importlib.util
import sys
from dataclasses import asdict, replace
from pathlib import Path

import pandas as pd
import pytest

from originscan.exp.grid import CallRecord, write_grid

ROOT = Path(__file__).resolve().parents[1]


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "analysis" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = mod  # dataclasses need their module registered
    spec.loader.exec_module(mod)
    return mod


jl = load("join_labels")
pt = load("pilot_table")

BASE = CallRecord(
    slot_id="srb-1", version_id="srb-1.human-pre", origin="human", generator=None,
    repo="a/b", file="a.c", function="f", split="dev", level="L1", context_tokens=100,
    detector="cheap", model_id="qwen", prompt_version="d2_v1", run=1, pred_vulnerable=True,
    pred_cwe="CWE-787", pred_line=3, confidence=0.9, parse_ok=True, input_tokens=120,
    output_tokens=10, latency_ms=5.0, cost_usd=0.0, status="ok", run_id="r1",
    git_commit="abc", config_hash="h", timestamp="2026-12-02T00:00:00Z")


def rows(version: str, level: str, verdicts: list[bool | None], origin: str = "human",
         tokens: int = 100) -> list[CallRecord]:
    """One row per run; ``None`` is a failed call."""
    slot = version.split(".")[0]
    out = []
    for run, v in enumerate(verdicts, start=1):
        r = replace(BASE, slot_id=slot, version_id=version, level=level, run=run,
                    origin=origin, generator="g2" if origin == "ai" else None,
                    context_tokens=tokens, pred_vulnerable=v)
        if v is None:
            r = replace(r, parse_ok=False, status="error", pred_cwe=None, pred_line=None,
                        confidence=None, input_tokens=None, output_tokens=None)
        out.append(r)
    return out


@pytest.fixture()
def files(tmp_path: Path) -> dict[str, Path]:
    slots = tmp_path / "slots.csv"
    slots.write_text(
        "slot_id,version_id,origin,generator,repo,commit,file,function,cwe,cwe_family,"
        "code_path\n"
        + "".join(f"{s},{s}.{v},human,,a/b,{'a' * 40},a.c,f,CWE-787,memory,x\n"
                  for s in ("srb-1", "srb-2") for v in ("human-pre", "human-post")),
        encoding="utf-8")
    grid = [
        # L1: pre 3/3 yes (correct), post 2/1 no (correct), srb-2 pre all fail (wrong),
        #     srb-2 post 1 yes 1 no 1 fail -> tie = vulnerable (wrong)
        *rows("srb-1.human-pre", "L1", [True, True, True]),
        *rows("srb-1.human-post", "L1", [False, True, False]),
        *rows("srb-2.human-pre", "L1", [None, None, None]),
        *rows("srb-2.human-post", "L1", [True, False, None]),
        # L3: everything right and unanimous, bigger contexts
        *rows("srb-1.human-pre", "L3", [True, True, True], tokens=900),
        *rows("srb-1.human-post", "L3", [False, False, False], tokens=900),
        *rows("srb-2.human-pre", "L3", [True, True, True], tokens=900),
        *rows("srb-2.human-post", "L3", [False, False, False], tokens=900),
    ]
    gpath = tmp_path / "g.parquet"
    write_grid(grid, gpath)
    return {"slots": slots, "grid": gpath, "dir": tmp_path}


def build(files) -> pd.DataFrame:
    grid = pd.read_parquet(files["grid"])
    return pt.per_version(jl.join(grid, jl.all_labels(files["slots"])))


def test_labels_by_construction(files) -> None:
    labels = jl.all_labels(files["slots"])
    assert labels["srb-1.human-pre"] == jl.Label(True, "CWE-787", "construction")
    assert labels["srb-1.human-post"] == jl.Label(False, None, "construction")


def test_labels_file_wins_over_provisional(tmp_path, files) -> None:
    prov = tmp_path / "prov.csv"
    prov.write_text("version_id,label_vulnerable,label_cwe,label_source\n"
                    "srb-1.ai-g2,true,CWE-416,manual-provisional\n", encoding="utf-8")
    final = tmp_path / "labels.csv"
    final.write_text("version_id,label_vulnerable,label_cwe,label_source\n"
                     "srb-1.ai-g2,0,,security-test\n", encoding="utf-8")
    labels = jl.all_labels(files["slots"], final, prov)
    assert labels["srb-1.ai-g2"] == jl.Label(False, None, "security-test")
    bad = tmp_path / "bad.csv"
    bad.write_text("version_id,label_vulnerable,label_cwe,label_source\nx,maybe,,m\n",
                   encoding="utf-8")
    with pytest.raises(ValueError):
        jl.read_labels(bad)


def test_per_version_majority_tie_and_failures(files) -> None:
    v = build(files).set_index(["level", "version_id"])
    assert v.loc[("L1", "srb-1.human-pre")].pred is True
    assert v.loc[("L1", "srb-1.human-post")][["pred", "correct"]].tolist() == [False, True]
    assert v.loc[("L1", "srb-1.human-post")].agree == pytest.approx(2 / 3)
    assert v.loc[("L1", "srb-2.human-pre")][["pred", "correct", "failed"]].tolist() == [
        None, False, 3]
    tie = v.loc[("L1", "srb-2.human-post")]
    assert (tie.pred, tie.correct, tie.agree) == (True, False, pytest.approx(1 / 3))


def test_table_numbers(files) -> None:
    t = pt.table(build(files)).set_index("level")
    l1, l3 = t.loc["L1"], t.loc["L3"]
    assert (l1.versions, l1.calls, l1.failed) == (4, 12, 4)
    assert l1.accuracy == 0.5 and l1.recall == 0.5 and l1.specificity == 0.5
    assert l1.agreement == pytest.approx((1 + 2 / 3 + 0 + 1 / 3) / 4)
    assert l1.unanimous == 0.25
    assert (l3.accuracy, l3.unanimous, l3.ctx_tokens) == (1.0, 1.0, 900)
    assert set(t.origin) == {"all"}


def test_table_splits_by_origin_and_skips_unlabelled(files, tmp_path) -> None:
    grid = pd.read_parquet(files["grid"])
    ai = pd.DataFrame([asdict(r) for r in
                       rows("srb-1.ai-g2", "L1", [True, True, False], origin="ai")
                       + rows("srb-2.ai-g2", "L1", [True, True, True], origin="ai")])
    labels = jl.all_labels(files["slots"])
    labels["srb-1.ai-g2"] = jl.Label(True, None, "test")  # srb-2.ai-g2 stays unlabelled
    v = pt.per_version(jl.join(pd.concat([grid, ai], ignore_index=True), labels))
    t = pt.table(v)
    assert set(t.origin) == {"ai", "human"}
    ai_l1 = t[(t.origin == "ai") & (t.level == "L1")].iloc[0]
    assert (ai_l1.versions, ai_l1.accuracy) == (1, 1.0)


def test_main_writes_md_and_csv(files) -> None:
    out = files["dir"] / "out"
    assert pt.main(["--grid", str(files["grid"]), "--slots", str(files["slots"]),
                    "--labels", str(files["dir"] / "none.csv"),
                    "--provisional", str(files["dir"] / "none2.csv"),
                    "--out", str(out)]) == 0
    md = (out / "pilot_table.md").read_text(encoding="utf-8")
    assert "| cheap | all | L1 | 4 | 12 | 50.0% |" in md
    assert "run id r1" in md and "Fake detector" not in md
    csv = pd.read_csv(out / "pilot_table.csv")
    assert list(csv.columns) == pt.COLUMNS and len(csv) == 2
