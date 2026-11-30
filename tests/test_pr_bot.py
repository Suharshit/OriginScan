"""Tests for the PR bot: comment renderer, `comment` and `upload` commands, Action inputs."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from originscan.cli.main import app
from originscan.report.pr_comment import MARKER, render_pr_comment, summarize

ROOT = Path(__file__).resolve().parents[1]


def step(slot: str, level: str, verdict: bool, conf: float, tokens: int,
         cwe: str | None = None, line: int | None = None) -> dict:
    return {"slot_id": slot, "level": level, "origin": "ai", "context_tokens": tokens,
            "context_items": [], "build_time_ms": 1.0, "detect_time_ms": 1.0,
            "finding": {"verdict": verdict, "cwe": cwe, "line": line, "confidence": conf,
                        "input_tokens": tokens + 50, "output_tokens": 10}}


REPORT = {
    "detector": {"kind": "llm", "role": "strong", "model_id": "nvidia/x:free", "k": 3},
    "functions": [
        {"slot_id": "copy@/w/src/a.c", "name": "copy", "file": "src/a.c", "start_line": 10,
         "end_line": 30, "origin": "ai", "origin_confidence": 0.95,
         "origin_evidence": ["Co-authored-by: Copilot"], "l3_tokens": 1000},
        {"slot_id": "len@/w/src/b.c", "name": "len", "file": "src/b.c", "start_line": 5,
         "end_line": 9, "origin": "human", "origin_confidence": 0.7,
         "origin_evidence": [], "l3_tokens": 600},
    ],
    "results": [
        step("copy@/w/src/a.c", "L1", True, 2 / 3, 100),
        step("copy@/w/src/a.c", "L2", True, 1.0, 300, cwe="CWE-787", line=4),
        step("len@/w/src/b.c", "L1", False, 1.0, 50),
    ],
    "errors": [],
}


def test_summarize_final_step_and_savings() -> None:
    s = summarize(REPORT)
    copy, ln = s["functions"]
    assert (copy["levels"], copy["vulnerable"], copy["line"]) == (["L1", "L2"], True, 13)
    assert (ln["levels"], ln["vulnerable"], ln["origin"]) == (["L1"], False, "human")
    assert (s["vulnerable"], s["ai"], s["human"]) == (1, 1, 1)
    assert s["context_tokens"] == (100 + 300 + 50) * 3
    assert s["l3_baseline_tokens"] == (1000 + 600) * 3


def test_comment_reads_like_a_review() -> None:
    md = render_pr_comment(REPORT, repo="acme/w", sha="abc", dashboard_url="https://d/pr/1")
    assert md.startswith(MARKER)
    assert "⚠️ 1 of 2 changed functions looks vulnerable" in md
    assert "🤖 1 AI-written" in md and "👤 1 human-written" in md
    assert "72% less than reading everything" in md  # 1 - 1350/4800
    assert "[`copy`](https://github.com/acme/w/blob/abc/src/a.c#L10)" in md
    line13 = "https://github.com/acme/w/blob/abc/src/a.c#L13"
    assert f"**CRITICAL** · CWE-787 · [line 13]({line13})" in md
    assert "## originscan · security review" in md
    assert "`ORIGIN →` AI · Co-authored-by: Copilot · line 13" in md
    assert "| Clear |" in md
    assert "| L1 → L2 |" in md and "3/3 runs agree" in md
    assert "2/3 runs agree → not sure enough, read more code" in md
    assert "Co-authored-by: Copilot" in md
    assert "[Open this pull request in the OriginScan dashboard](https://d/pr/1)" in md
    assert "`nvidia/x:free`, 3 runs per check" in md


def test_comment_without_links_or_functions() -> None:
    md = render_pr_comment({"results": [], "functions": []})
    assert "No changed C/C++ functions" in md and "](" not in md
    md2 = render_pr_comment(REPORT)
    assert "`copy`" in md2 and "https://github.com" not in md2


def test_comment_command_writes_file(tmp_path: Path) -> None:
    rep = tmp_path / "report.json"
    rep.write_text(json.dumps(REPORT), encoding="utf-8")
    out = tmp_path / "c.md"
    res = CliRunner().invoke(app, ["comment", "--report", str(rep), "--out", str(out),
                                   "--repo-slug", "acme/w", "--sha", "abc"])
    assert res.exit_code == 0, res.output
    assert out.read_text(encoding="utf-8").startswith(MARKER)


class _Sink(BaseHTTPRequestHandler):
    received: list[tuple[str, str, dict]] = []

    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        _Sink.received.append((self.path, self.headers["Authorization"], body))
        out = json.dumps({"url": "https://dash/repos/acme/w/pull/7"}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *args) -> None:
        pass


@pytest.fixture()
def sink():
    _Sink.received = []
    srv = HTTPServer(("127.0.0.1", 0), _Sink)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_upload_posts_report_with_token(tmp_path: Path, sink: str) -> None:
    rep = tmp_path / "report.json"
    rep.write_text(json.dumps(REPORT), encoding="utf-8")
    res = CliRunner().invoke(app, [
        "upload", "--report", str(rep), "--url", sink + "/", "--token", "s3cret",
        "--repo-slug", "acme/w", "--pr", "7", "--sha", "abc", "--title", "Add copy",
        "--author", "dev"])
    assert res.exit_code == 0, res.output
    assert "https://dash/repos/acme/w/pull/7" in res.output
    path, auth, body = _Sink.received[0]
    assert (path, auth) == ("/api/ingest", "Bearer s3cret")
    assert (body["repo"], body["pr_number"], body["pr_title"]) == ("acme/w", 7, "Add copy")
    assert body["summary"]["vulnerable"] == 1 and body["report"]["detector"]["k"] == 3


def test_upload_failure_exits_1(tmp_path: Path) -> None:
    rep = tmp_path / "report.json"
    rep.write_text(json.dumps(REPORT), encoding="utf-8")
    res = CliRunner().invoke(app, [
        "upload", "--report", str(rep), "--url", "http://127.0.0.1:9", "--token", "t",
        "--repo-slug", "acme/w", "--pr", "1", "--sha", "abc"])
    assert res.exit_code == 1


def test_action_has_bot_inputs() -> None:
    action = yaml.safe_load((ROOT / "action" / "action.yml").read_text(encoding="utf-8"))
    for name in ("detector", "detector-role", "runs", "dashboard-url", "dashboard-token"):
        assert name in action["inputs"]
    steps = [s["name"] for s in action["runs"]["steps"]]
    assert steps.index("Upload to dashboard and render comment") < steps.index(
        "Post or print comment")
