"""Tests for P5-06: k-run agreement detector and ``originscan scan --detector llm``.

Offline: a scripted detector stands in for the LLM (no network, no API key).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from typer.testing import CliRunner

from originscan.cli.main import app
from originscan.exp.agreement import AgreementDetector, combine
from originscan.exp.llm import STATUS_ERROR, STATUS_OK, LLMCall, prepare_runtime
from originscan.interfaces import Context, Finding

FIXTURES = Path(__file__).resolve().parent / "fixtures"
MULTIFILE = FIXTURES / "multifile"
CTX = Context(text="int f(){return 0;}", tokens=10, items=[])

DIFF = """\
diff --git a/utils.c b/utils.c
--- a/utils.c
+++ b/utils.c
@@ -28,4 +28,5 @@ int compute_hash(Record* r) {
     int hash = r->id * 31;
     for (int i = 0; r->name[i]; i++) {
         hash = hash * 31 + r->name[i];
+        hash ^= (hash >> 16);
     }
"""


def ok(verdict: bool, cwe: str | None = "CWE-787", line: int | None = 3) -> LLMCall:
    f = Finding(verdict=verdict, cwe=cwe, line=line, confidence=0.9,
                input_tokens=100, output_tokens=10)
    return LLMCall(f, True, STATUS_OK, 100, 10, 5.0, False, "{}", None,
                   model_id="m", provider="p")


def failed() -> LLMCall:
    return LLMCall(None, False, STATUS_ERROR, None, None, None, False, None, "boom",
                   model_id="m", provider="p")


# ---------------------------------------------------------------------------
# combine()
# ---------------------------------------------------------------------------


def test_unanimous_vulnerable() -> None:
    f = combine([ok(True), ok(True), ok(True)], 3)
    assert (f["verdict"], f["confidence"], f["cwe"], f["line"]) == (True, 1.0, "CWE-787", 3)
    assert (f["input_tokens"], f["output_tokens"]) == (300, 30)


def test_two_of_three_and_cwe_mode_from_majority_only() -> None:
    f = combine([ok(False, None, None), ok(True, "CWE-416", 7), ok(True, "CWE-416", 9)], 3)
    assert (f["verdict"], f["confidence"], f["cwe"], f["line"]) == (True, 0.6667, "CWE-416", 7)


def test_failures_lower_confidence_and_tie_flags_vulnerable() -> None:
    f = combine([ok(True), ok(False), failed()], 3)
    assert f["verdict"] is True and f["confidence"] == pytest.approx(1 / 3, abs=1e-3)
    assert f["input_tokens"] == 200  # failed call reported no usage


def test_all_failed_is_safe_with_zero_confidence() -> None:
    f = combine([failed(), failed(), failed()], 3)
    assert (f["verdict"], f["confidence"], f["cwe"]) == (False, 0.0, None)


# ---------------------------------------------------------------------------
# AgreementDetector
# ---------------------------------------------------------------------------


@dataclass
class Scripted:
    """Grid-style detector; ``plan[run]`` is the verdict for that run number."""

    plan: dict[int, bool | None]  # None = the call failed
    name: str = "cheap"
    model_id: str = "qwen-test"
    seen: list[int] = field(default_factory=list)

    def call(self, ctx, run):
        self.seen.append(run)
        verdict = self.plan[run]
        return failed() if verdict is None else ok(verdict)


def test_runs_are_always_one_to_k_for_the_shared_cache() -> None:
    inner = Scripted({1: True, 2: True, 3: True})
    det = AgreementDetector(inner, k=3)
    det.run(CTX, run=5)  # escalation step 5 still asks runs 1..3
    assert inner.seen == [1, 2, 3] and det.name == "cheap"


def test_failed_runs_are_logged(caplog) -> None:
    det = AgreementDetector(Scripted({1: True, 2: None, 3: False}), k=3)
    with caplog.at_level("WARNING", logger="originscan.exp.agreement"):
        f = det.run(CTX)
    assert f["confidence"] == pytest.approx(1 / 3, abs=1e-3)
    assert len(caplog.records) == 1
    msg = caplog.records[0].getMessage()
    assert "run 2/3" in msg and "error" in msg and "boom" in msg


def test_answered_runs_log_nothing(caplog) -> None:
    det = AgreementDetector(Scripted({1: True, 2: True, 3: False}), k=3)
    with caplog.at_level("WARNING", logger="originscan.exp.agreement"):
        det.run(CTX)
    assert caplog.records == []


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


@pytest.fixture()
def diff_file(tmp_path: Path) -> Path:
    p = tmp_path / "pr.diff"
    p.write_text(DIFF, encoding="utf-8")
    return p


def scan(diff_file: Path, out: Path, *extra: str):
    return CliRunner().invoke(app, ["scan", "--diff", str(diff_file), "--repo", str(MULTIFILE),
                                    "--format", "json", "--out", str(out), *extra])


def patch_llm(monkeypatch, plan: dict[int, bool]) -> Scripted:
    inner = Scripted(plan)
    from originscan.exp import llm

    monkeypatch.setattr(llm.LLMDetector, "from_config",
                        classmethod(lambda cls, role, cfg, **kw: inner))
    return inner


def test_scan_llm_unanimous_stops_at_start_level(diff_file, tmp_path, monkeypatch) -> None:
    inner = patch_llm(monkeypatch, {1: True, 2: True, 3: True})
    res = scan(diff_file, tmp_path / "out", "--detector", "llm")
    assert res.exit_code == 0, res.output
    assert "Detector: cheap (qwen-test), k=3" in res.output
    report = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    results = report["results"]
    assert len(results) == 1  # confidence 1.0 >= tau 0.7: no escalation
    assert inner.seen == [1, 2, 3]
    assert report["summary"]["total_findings"] == 1
    assert report["summary"]["total_input_tokens"] == 300


def test_scan_llm_disagreement_escalates(diff_file, tmp_path, monkeypatch) -> None:
    inner = patch_llm(monkeypatch, {1: True, 2: False, 3: True})  # 2/3 < tau 0.7
    res = scan(diff_file, tmp_path / "out", "--detector", "llm")
    assert res.exit_code == 0, res.output
    report = json.loads((tmp_path / "out" / "report.json").read_text(encoding="utf-8"))
    assert len(report["results"]) == 3  # L1 -> L2 -> L3
    assert inner.seen == [1, 2, 3] * 3


def test_scan_runs_flag_sets_k(diff_file, tmp_path, monkeypatch) -> None:
    inner = patch_llm(monkeypatch, {1: True})
    res = scan(diff_file, tmp_path / "out", "--detector", "llm", "--runs", "1")
    assert res.exit_code == 0, res.output
    assert inner.seen == [1] and "k=1" in res.output


def test_scan_default_is_still_fake(diff_file, tmp_path) -> None:
    res = scan(diff_file, tmp_path / "out")
    assert res.exit_code == 0 and "Detector:" not in res.output


@pytest.mark.parametrize("args", [["--detector", "gpt"], ["--detector", "llm", "--runs", "0"]])
def test_scan_rejects_bad_detector_flags(diff_file, tmp_path, args) -> None:
    res = scan(diff_file, tmp_path / "out", *args)
    assert res.exit_code == 2


def test_scan_llm_without_api_key_exits_2(diff_file, tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.delenv("VLLM_API_KEY", raising=False)
    cfg = Path(__file__).resolve().parents[1] / "config" / "experiment.yaml"
    res = scan(diff_file, tmp_path / "out", "--detector", "llm",
               "--experiment-config", str(cfg))
    assert res.exit_code == 2
    assert "VLLM_API_KEY" in res.output


def test_prepare_runtime_reads_env_without_overriding(tmp_path, monkeypatch) -> None:
    env = tmp_path / ".env"
    env.write_text("# keys\nA_KEY=from-file  # comment\nB_KEY='quoted'\n", encoding="utf-8")
    monkeypatch.setenv("A_KEY", "already-set")
    monkeypatch.delenv("B_KEY", raising=False)
    prepare_runtime(env)
    import os

    assert os.environ["A_KEY"] == "already-set" and os.environ["B_KEY"] == "quoted"
    monkeypatch.delenv("B_KEY")


def test_near_change_functions_are_skipped_unless_asked(diff_file, tmp_path, monkeypatch) -> None:
    from originscan.context import diff as diff_mod
    from originscan.context.diff import ChangedFunction

    real = diff_mod.map_hunks_to_functions

    def with_neighbour(hunks, symbols):
        found = real(hunks, symbols)
        return found + [ChangedFunction("log_message", "utils.c", 12, 14, "near_change", [])]

    monkeypatch.setattr(diff_mod, "map_hunks_to_functions", with_neighbour)
    out = tmp_path / "a"
    res = scan(diff_file, out)
    assert res.exit_code == 0, res.output
    names = [f["name"] for f in json.loads((out / "report.json").read_text())["functions"]]
    assert names == ["compute_hash"]

    out2 = tmp_path / "b"
    res2 = scan(diff_file, out2, "--include-nearby")
    assert res2.exit_code == 0, res2.output
    names2 = [f["name"] for f in json.loads((out2 / "report.json").read_text())["functions"]]
    assert names2 == ["compute_hash", "log_message"]
