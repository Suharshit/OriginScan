"""Tests for exp/run.py (P5-03): slots.csv loader, grid writer, worktrees, runner, CLI.

All offline: a throwaway git repo made from P4's multi-file fixture stands in for the
real clones, and fake detectors stand in for the models.
"""

from __future__ import annotations

import csv
import json
import shutil
import subprocess
import threading
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest
import yaml

from originscan.context.tokens import WhitespaceCounter
from originscan.exp.corpus import SLOT_COLUMNS, SlotRow, read_slots
from originscan.exp.grid import (
    GRID_COLUMNS,
    STATUS_CONTEXT_ERROR,
    CallRecord,
    read_grid,
    write_grid,
)
from originscan.exp.llm import STATUS_ERROR, STATUS_OK, LLMCall, QuotaExhaustedError
from originscan.exp.run import (
    FakeGridDetector,
    GitCheckouts,
    RunMeta,
    config_hash,
    main,
    run_grid,
)
from originscan.interfaces import Finding

MULTIFILE = Path(__file__).parent / "fixtures" / "multifile"
REPO = "acme/widgets"
AI_BODY = (
    "{\n    /* AI version */\n    int h = 7;\n"
    "    log_message(\"hashing\");\n    return h ^ r->id;\n}"
)

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def git(cwd: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
         "-C", str(cwd), *args], capture_output=True, text=True, check=True)
    return out.stdout.strip()


def make_clone(repos: Path) -> tuple[str, str]:
    """Clone under repos/acme__widgets with two commits; return (parent, fixing) SHAs."""
    base = repos / "acme__widgets"
    shutil.copytree(MULTIFILE, base)
    git(base, "init", "-q")
    git(base, "add", "-A")
    git(base, "commit", "-q", "-m", "pre")
    parent = git(base, "rev-parse", "HEAD")
    utils = base / "utils.c"
    utils.write_text(utils.read_text(encoding="utf-8").replace("compute_hash(Record* r) {",
                     "compute_hash(Record* r) {\n    /* fixed */"), encoding="utf-8")
    git(base, "commit", "-q", "-am", "fix")
    return parent, git(base, "rev-parse", "HEAD")


def slot(variant: str, commit: str, function: str = "compute_hash") -> SlotRow:
    ai = variant.startswith("ai-")
    return SlotRow(
        slot_id="srb-1", version_id=f"srb-1.{variant}", origin="ai" if ai else "human",
        generator=variant[3:] if ai else None, repo=REPO, commit=commit, file="utils.c",
        function=function, cwe="CWE-787", cwe_family="memory",
        code_path=f"bodies/srb-1/{variant}.c")


def write_slots(path: Path, rows: list[SlotRow]) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(SLOT_COLUMNS)
        for r in rows:
            w.writerow([getattr(r, c) or "" for c in SLOT_COLUMNS])


@dataclass
class ScriptedDetector:
    """Counts calls (by run number); can fail chosen runs or hit a quota after n calls."""

    name: str = "scripted"
    model_id: str = "m"
    fail: set[int] = field(default_factory=set)
    quota_after: int | None = None
    calls: list[int] = field(default_factory=list)
    lock: threading.Lock = field(default_factory=threading.Lock)

    def call(self, ctx, run):
        with self.lock:
            if self.quota_after is not None and len(self.calls) >= self.quota_after:
                raise QuotaExhaustedError("tokens per day")
            self.calls.append(run)
        if run in self.fail:
            return LLMCall(None, False, STATUS_ERROR, None, None, None, False, None, "boom",
                           model_id=self.model_id, provider="p")
        f = Finding(verdict=run % 2 == 1, cwe="CWE-787", line=2, confidence=0.9,
                    input_tokens=ctx["tokens"], output_tokens=7)
        return LLMCall(f, True, STATUS_OK, ctx["tokens"], 7, 12.5, False, "{}", None,
                       model_id=self.model_id, provider="p")


@pytest.fixture()
def tree(tmp_path: Path) -> Path:
    t = tmp_path / "tree"
    shutil.copytree(MULTIFILE, t)
    return t


@pytest.fixture()
def data_dir(tmp_path: Path) -> Path:
    d = tmp_path / "data"
    (d / "bodies" / "srb-1").mkdir(parents=True)
    (d / "bodies" / "srb-1" / "ai-g1.c").write_text(AI_BODY, encoding="utf-8")
    return d


META = RunMeta("run-1", "abc", "h1")
SHA = "a" * 40


def go(slots, dets, tree, data_dir, grid, **kw):
    kw.setdefault("levels", ["L1", "L2", "L3"])
    kw.setdefault("runs", 3)
    return run_grid(slots, dets, split={REPO: "dev"}, checkout=lambda repo, commit: tree,
                    data_dir=data_dir, grid_path=grid, meta=META, counter=WhitespaceCounter(),
                    caps={"L1": 2000, "L2": 6000, "L3": 15000}, log=lambda _m: None, **kw)


# ---------------------------------------------------------------------------
# slots.csv
# ---------------------------------------------------------------------------


def test_read_slots_roundtrip(tmp_path: Path) -> None:
    rows = [slot("human-pre", SHA), slot("ai-g1", "b" * 40)]
    write_slots(tmp_path / "slots.csv", rows)
    got = read_slots(tmp_path / "slots.csv")
    assert got == rows
    assert [r.variant for r in got] == ["human-pre", "ai-g1"]


@pytest.mark.parametrize("change", [
    {"version_id": "srb-2.human-pre"},             # slot mismatch
    {"version_id": "srb-1-human-pre"},             # no dot
    {"origin": "ai"},                              # human variant with ai origin
    {"generator": "g1"},                           # human with a generator
    {"repo": "Acme/Widgets"},                      # not normalised
    {"commit": "abc123"},                          # short SHA
    {"function": ""},
])
def test_read_slots_rejects_bad_rows(tmp_path: Path, change: dict) -> None:
    write_slots(tmp_path / "slots.csv", [replace(slot("human-pre", SHA), **change)])
    with pytest.raises(ValueError):
        read_slots(tmp_path / "slots.csv")


def test_read_slots_rejects_duplicates_and_wrong_ai_variant(tmp_path: Path) -> None:
    write_slots(tmp_path / "a.csv", [slot("human-pre", SHA), slot("human-pre", SHA)])
    with pytest.raises(ValueError, match="duplicate"):
        read_slots(tmp_path / "a.csv")
    write_slots(tmp_path / "b.csv", [replace(slot("ai-g1", SHA), generator="g2")])
    with pytest.raises(ValueError):
        read_slots(tmp_path / "b.csv")


# ---------------------------------------------------------------------------
# Grid file
# ---------------------------------------------------------------------------


def test_write_grid_keeps_types_of_all_null_columns(tmp_path: Path) -> None:
    import pyarrow.parquet as pq

    rec = CallRecord(
        slot_id="srb-1", version_id="srb-1.human-pre", origin="human", generator=None,
        repo=REPO, file="utils.c", function="f", split="dev", level="L1", context_tokens=0,
        detector="d", model_id="m", prompt_version="", run=1, pred_vulnerable=None,
        pred_cwe=None, pred_line=None, confidence=None, parse_ok=False, input_tokens=None,
        output_tokens=None, latency_ms=None, cost_usd=None, status="error", run_id="r",
        git_commit="c", config_hash="h", timestamp="2026-11-30T00:00:00Z")
    path = tmp_path / "g.parquet"
    write_grid([replace(rec, run=2), rec], path)
    assert read_grid(path) == [rec, replace(rec, run=2)]  # sorted by call key
    schema = pq.read_schema(path)
    assert tuple(schema.names) == GRID_COLUMNS
    assert str(schema.field("pred_vulnerable").type) == "bool"
    assert str(schema.field("pred_line").type) == "int64"
    assert str(schema.field("confidence").type) == "double"


# ---------------------------------------------------------------------------
# Worktrees
# ---------------------------------------------------------------------------


@needs_git
def test_git_checkouts_one_worktree_per_commit(tmp_path: Path) -> None:
    repos = tmp_path / "repos"
    parent, fixing = make_clone(repos)
    co = GitCheckouts(repos)
    pre, post = co(REPO, parent), co(REPO, fixing)
    assert pre.name == f"acme__widgets@{parent[:12]}" and pre != post
    assert "/* fixed */" not in (pre / "utils.c").read_text(encoding="utf-8")
    assert "/* fixed */" in (post / "utils.c").read_text(encoding="utf-8")
    assert co(REPO, parent) == pre  # reused


def test_git_checkouts_missing_clone(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="P2-02"):
        GitCheckouts(tmp_path)(REPO, SHA)


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


def test_full_grid_one_row_per_call(tree: Path, data_dir: Path, tmp_path: Path) -> None:
    grid = tmp_path / "grid" / "run-1.parquet"
    slots = [slot("human-pre", SHA), slot("ai-g1", SHA)]
    s = go(slots, [FakeGridDetector()], tree, data_dir, grid)
    rows = read_grid(grid)
    assert s.rows == s.new == len(rows) == 2 * 3 * 3
    assert {(r.version_id, r.level, r.run) for r in rows} == {
        (v.version_id, lv, k) for v in slots for lv in ("L1", "L2", "L3") for k in (1, 2, 3)}
    assert all(r.status == "ok" and r.parse_ok and r.split == "dev" for r in rows)
    assert {(r.run_id, r.git_commit, r.config_hash) for r in rows} == {("run-1", "abc", "h1")}
    ai = [r for r in rows if r.origin == "ai"]
    assert {r.generator for r in ai} == {"g1"} and all(r.cost_usd == 0.0 for r in rows)
    tok = {lv: max(r.context_tokens for r in rows if r.level == lv and r.origin == "human")
           for lv in ("L1", "L2", "L3")}
    assert 0 < tok["L1"] <= tok["L2"] <= tok["L3"]


def test_ai_version_is_scanned_with_its_own_body(tree: Path, data_dir: Path,
                                                 tmp_path: Path) -> None:
    seen: list[str] = []

    @dataclass
    class Spy(FakeGridDetector):
        def call(self, ctx, run):
            seen.append(ctx["text"])
            return super().call(ctx, run)

    go([slot("ai-g1", SHA)], [Spy()], tree, data_dir, tmp_path / "g.parquet",
       levels=["L1"], runs=1)
    assert "AI version" in seen[0]


def test_resume_keeps_final_rows_and_retries_errors(tree: Path, data_dir: Path,
                                                    tmp_path: Path) -> None:
    grid = tmp_path / "g.parquet"
    det = ScriptedDetector(fail={2})
    one = [slot("human-pre", SHA)]
    first = go(one, [det], tree, data_dir, grid, levels=["L1", "L2"])
    assert first.statuses == {"ok": 4, "error": 2} and len(det.calls) == 6

    det.fail.clear()
    det.calls.clear()
    second = go(one, [det], tree, data_dir, grid, levels=["L1", "L2"])
    assert det.calls == [2, 2]  # only the two failed calls are redone
    assert (second.kept, second.new, second.rows) == (4, 2, 6)
    assert {r.status for r in read_grid(grid)} == {"ok"}

    det.calls.clear()
    third = go(one, [det], tree, data_dir, grid, levels=["L1", "L2"])
    assert det.calls == [] and third.new == 0 and third.rows == 6


def test_quota_stops_cleanly_and_resume_finishes(tree: Path, data_dir: Path,
                                                 tmp_path: Path) -> None:
    grid = tmp_path / "g.parquet"
    det = ScriptedDetector(quota_after=4)
    slots = [slot("human-pre", SHA), slot("human-post", SHA)]
    s = go(slots, [det], tree, data_dir, grid, levels=["L1"], runs=3)
    assert s.stopped and s.stopped.startswith("quota")
    assert 0 < len(read_grid(grid)) < 6

    det.quota_after = None
    s2 = go(slots, [det], tree, data_dir, grid, levels=["L1"], runs=3)
    assert s2.stopped is None and s2.rows == 6


def test_context_failure_becomes_rows_not_a_crash(tree: Path, data_dir: Path,
                                                  tmp_path: Path) -> None:
    grid = tmp_path / "g.parquet"
    slots = [slot("human-pre", SHA, function="no_such_function"), slot("human-post", SHA)]
    s = go(slots, [FakeGridDetector()], tree, data_dir, grid, levels=["L1"], runs=2)
    rows = read_grid(grid)
    bad = [r for r in rows if r.version_id == "srb-1.human-pre"]
    assert len(rows) == 4 and {r.status for r in bad} == {STATUS_CONTEXT_ERROR}
    assert all(r.pred_vulnerable is None and r.context_tokens == 0 for r in bad)
    assert s.errors and s.errors[0]["version_id"] == "srb-1.human-pre"


def test_parallel_workers_give_the_same_grid(tree: Path, data_dir: Path,
                                             tmp_path: Path) -> None:
    slots = [slot("human-pre", SHA), slot("ai-g1", SHA)]
    go(slots, [FakeGridDetector()], tree, data_dir, tmp_path / "a.parquet", workers=1)
    go(slots, [FakeGridDetector()], tree, data_dir, tmp_path / "b.parquet", workers=4)

    def strip(rows):
        return [replace(r, timestamp="", latency_ms=None) for r in rows]

    assert strip(read_grid(tmp_path / "a.parquet")) == strip(read_grid(tmp_path / "b.parquet"))


def test_two_detectors_and_prices(tree: Path, data_dir: Path, tmp_path: Path) -> None:
    grid = tmp_path / "g.parquet"
    dets = [FakeGridDetector(), ScriptedDetector(name="paid")]
    go([slot("human-pre", SHA)], dets, tree, data_dir, grid, levels=["L1"], runs=1,
       prices={"paid": (1.0, 2.0)})
    by = {r.detector: r for r in read_grid(grid)}
    assert set(by) == {"fake", "paid"}
    assert by["paid"].cost_usd == pytest.approx((by["paid"].input_tokens + 7 * 2) / 1e6)


def test_unknown_repo_in_split_fails_fast(tree: Path, data_dir: Path, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="split.csv"):
        run_grid([slot("human-pre", SHA)], [FakeGridDetector()], split={},
                 checkout=lambda *_: tree, data_dir=data_dir, grid_path=tmp_path / "g.parquet",
                 meta=META, counter=WhitespaceCounter(), caps={})


def test_config_hash_changes_with_settings() -> None:
    cfg = {"caps": {"L1": 1}}
    assert config_hash(cfg, {"runs": 3}) == config_hash(cfg, {"runs": 3})
    assert config_hash(cfg, {"runs": 3}) != config_hash(cfg, {"runs": 2})
    assert config_hash(cfg, {"runs": 3}) != config_hash({"caps": {"L1": 2}}, {"runs": 3})


# ---------------------------------------------------------------------------
# CLI, end to end on a real git clone
# ---------------------------------------------------------------------------


@needs_git
def test_cli_dry_run_resume_and_manifest(tmp_path: Path, monkeypatch, capsys) -> None:
    monkeypatch.chdir(tmp_path)
    parent, fixing = make_clone(tmp_path / "data" / "repos")
    rows = [slot("human-pre", parent), slot("human-post", fixing), slot("ai-g1", fixing)]
    write_slots(tmp_path / "data" / "slots.csv", rows)
    (tmp_path / "data" / "split.csv").write_text(f"repo,split\n{REPO},dev\n", encoding="utf-8")
    (tmp_path / "data" / "bodies" / "srb-1").mkdir(parents=True)
    (tmp_path / "data" / "bodies" / "srb-1" / "ai-g1.c").write_text(AI_BODY, encoding="utf-8")
    cfg = yaml.safe_load((Path(__file__).resolve().parents[1] / "config" / "experiment.yaml")
                         .read_text(encoding="utf-8"))
    (tmp_path / "experiment.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")
    args = ["--config", "experiment.yaml", "--detector", "fake", "--run-id", "dry"]

    assert main([*args, "--variants", "human-pre", "human-post"]) == 0
    grid = tmp_path / "data" / "grid" / "dry.parquet"
    assert len(read_grid(grid)) == 2 * 3 * 3

    # Resume with the same settings, now with the AI version too: only its 9 calls are new.
    assert main(args) == 0
    assert len(read_grid(grid)) == 3 * 3 * 3
    manifest = json.loads((tmp_path / "data" / "grid" / "dry.manifest.json").read_text())
    assert (manifest["rows_kept_on_resume"], manifest["rows_new"]) == (18, 9)
    assert manifest["status"] == "complete" and manifest["tokenizer"] == "whitespace"
    assert manifest["detectors"]["fake"]["model_id"] == "fake"
    assert manifest["caps"] == {"L1": 2000, "L2": 6000, "L3": 15000}
    assert len(manifest["slots_sha256"]) == 64 and manifest["runs"] == 3
    assert (tmp_path / "data" / "repos" / f"acme__widgets@{parent[:12]}").is_dir()

    # Different settings under the same run id are refused, so one grid = one config.
    capsys.readouterr()
    assert main([*args, "--runs", "2"]) == 2
    assert "new run id" in capsys.readouterr().err
