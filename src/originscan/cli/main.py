"""OriginScan CLI — Typer application.

Commands:
  originscan scan    — scan a diff for vulnerabilities
  originscan context — print context for a function at a given level
  originscan index   — build/refresh the repo index

See design.md §8.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import typer

if TYPE_CHECKING:
    from originscan.interfaces import DetectorAdapter

logger = logging.getLogger(__name__)

app = typer.Typer(
    name="originscan",
    help=(
        "OriginScan -- vulnerability scanner that adapts "
        "context depth based on code provenance."
    ),
    no_args_is_help=True,
)


@app.command()
def scan(
    repo: str = typer.Option(".", help="Path to the repository root"),
    diff: str = typer.Option(
        ...,
        help="Path to a diff file, or a git range "
        "(e.g. origin/main...HEAD) resolved in --repo",
    ),
    policy: str | None = typer.Option(None, help="Path to policy.yaml"),
    budget: int | None = typer.Option(
        None, help="Per-PR token budget cap"
    ),
    out: str | None = typer.Option(
        None, help="Output directory for reports"
    ),
    output_format: str = typer.Option(
        "json,md", "--format",
        help="Output formats (comma-separated: json, md)",
    ),
    fail_on_findings: bool = typer.Option(
        False, "--fail-on-findings", help="Exit 1 if findings"
    ),
    detector_kind: str = typer.Option(
        "fake", "--detector",
        help="fake (deterministic, no API) or llm (the D2 detector, k runs)",
    ),
    detector_role: str = typer.Option(
        "cheap", "--detector-role",
        help="LLM detector role in experiment.yaml (cheap, strong)",
    ),
    experiment_config: str | None = typer.Option(
        None, "--experiment-config",
        help="experiment.yaml for --detector llm "
        "(default: ./config/experiment.yaml, else the one shipped with OriginScan)",
    ),
    runs: int | None = typer.Option(
        None, "--runs",
        help="k runs per call for --detector llm (default: runs_per_call)",
    ),
    include_nearby: bool = typer.Option(
        False, "--include-nearby",
        help="Also scan unchanged functions within 3 lines of an edit",
    ),
) -> None:
    """Scan a diff or PR for vulnerabilities."""
    import time
    from pathlib import Path

    from originscan.context.builders import PathResolver, build_context
    from originscan.context.callgraph import CallGraph
    from originscan.context.diff import map_hunks_to_functions, parse_diff
    from originscan.context.index import RepoIndex
    from originscan.context.parser import parse_file
    from originscan.context.tokens import create_counter
    from originscan.detectors import FakeDetector
    from originscan.policy import PolicyConfig, default_policy, load_policy
    from originscan.provenance.git import (
        GitDiffError,
        SubprocessGit,
        git_diff_range,
    )
    from originscan.provenance.reader import detect_origin
    from originscan.report.json_report import (
        generate_json_report,
        save_json_report,
    )
    from originscan.report.markdown_report import save_markdown_report
    from originscan.runner import RunResult, escalate_scan

    repo_path = Path(repo).resolve()

    # ── Validate --format ────────────────────────────────────────
    allowed_formats = {"json", "md"}
    requested_formats = {f.strip() for f in output_format.split(",")}
    invalid = requested_formats - allowed_formats
    if invalid:
        typer.echo(
            f"Invalid format(s): {', '.join(sorted(invalid))}. "
            f"Allowed: json, md",
            err=True,
        )
        raise typer.Exit(2)

    # ── Validate --detector ──────────────────────────────────────
    if detector_kind not in ("fake", "llm"):
        typer.echo(
            f"Invalid --detector {detector_kind!r}. Allowed: fake, llm", err=True
        )
        raise typer.Exit(2)
    if runs is not None and runs <= 0:
        typer.echo("--runs must be a positive integer.", err=True)
        raise typer.Exit(2)

    # ── Validate --budget ────────────────────────────────────────
    if budget is not None and budget <= 0:
        typer.echo("--budget must be a positive integer.", err=True)
        raise typer.Exit(2)

    # ── Load policy ──────────────────────────────────────────────
    pol: PolicyConfig
    if policy is not None:
        try:
            pol = load_policy(policy)
        except FileNotFoundError:
            typer.echo(f"Policy file not found: {policy}", err=True)
            raise typer.Exit(2) from None
    else:
        pol = default_policy()

    # ── Read diff (file path or git range) ────────────────────────
    diff_path = Path(diff)
    if diff_path.exists():
        diff_text = diff_path.read_text(encoding="utf-8")
    else:
        # Treat as a git range
        try:
            diff_text = git_diff_range(str(repo_path), diff)
        except GitDiffError as e:
            typer.echo(f"Cannot read diff: {e}", err=True)
            raise typer.Exit(2) from None

    # ── Parse diff and find affected functions ───────────────────
    hunks = parse_diff(diff_text)
    if not hunks:
        typer.echo("No hunks found in diff.")
        raise typer.Exit(0)

    # Build index and call graph
    typer.echo(f"Indexing {repo_path}...")
    idx = RepoIndex.build(repo_path)
    graph = CallGraph.build(idx)

    # Map hunks to functions — normalize symbol paths to match diff
    from dataclasses import replace as dc_replace

    affected_files = {h.file for h in hunks}
    all_symbols = []
    for f in sorted(affected_files):
        fp = repo_path / f
        if fp.exists():
            raw_syms = parse_file(fp)
            # Normalize file paths to relative (matching diff paths)
            for sym in raw_syms:
                try:
                    rel = Path(sym.file).relative_to(
                        repo_path.as_posix()
                    ).as_posix()
                except ValueError:
                    rel = f
                all_symbols.append(dc_replace(sym, file=rel))

    changed_funcs = map_hunks_to_functions(hunks, all_symbols)
    if not include_nearby:
        # "near_change" functions were not edited, only sit next to an edit
        changed_funcs = [f for f in changed_funcs if f.change_type != "near_change"]
    if not changed_funcs:
        typer.echo("No functions affected by diff.")
        raise typer.Exit(0)

    typer.echo(f"Found {len(changed_funcs)} affected function(s).")

    # ── Provenance + escalation per function ─────────────────────
    detector: DetectorAdapter
    if detector_kind == "llm":
        try:
            detector = _llm_detector(detector_role, experiment_config, runs)
        except (ImportError, ValueError, FileNotFoundError, KeyError) as e:
            typer.echo(f"Cannot set up --detector llm: {e}", err=True)
            raise typer.Exit(2) from None
        typer.echo(
            f"Detector: {detector_role} ({detector.inner.model_id}), "
            f"k={detector.k}"
        )
    else:
        detector = FakeDetector()
    counter = create_counter()
    resolver = PathResolver()
    git = SubprocessGit(str(repo_path))

    effective_budget = budget if budget is not None else pol.escalation_budget

    run_result = RunResult(
        config_hash="",
        tokenizer_name=counter.name,
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        total_slots=len(changed_funcs),
    )

    # Known AI identities: the scanned repo's config/agents.yaml, else OriginScan's own
    from originscan.config import load_agents_config

    local_cfg = repo_path / "config"
    shipped_cfg = Path(__file__).resolve().parents[3] / "config"
    agents_cfg = load_agents_config(
        local_cfg if (local_cfg / "agents.yaml").exists() else shipped_cfg
    )
    agent_names = [a.name for a in agents_cfg.agents if a.name]
    agent_emails = [e for a in agents_cfg.agents for e in a.emails]

    run_result.detector = {
        "kind": detector_kind,
        "role": detector_role if detector_kind == "llm" else None,
        "model_id": getattr(getattr(detector, "inner", None), "model_id", "fake"),
        "k": getattr(detector, "k", 1),
    }

    for cf in changed_funcs:
        # slot_id needs absolute path for PathResolver
        abs_file = (repo_path / cf.file).as_posix()
        slot_id = f"{cf.name}@{abs_file}"

        # 1. Provenance: detect origin
        evidence: list[str] = []
        origin_conf = 0.0
        try:
            commits = git.commits_for_lines(
                cf.file, cf.start_line, cf.end_line
            )
            prov = detect_origin(
                commits, agent_names=agent_names, agent_emails=agent_emails
            )
            origin = prov.origin
            evidence = list(prov.evidence)
            origin_conf = prov.confidence
        except Exception:
            logger.warning(
                "Git metadata unavailable for %s, "
                "falling back to unknown",
                slot_id,
            )
            origin = "unknown"

        # Size of the full L3 context, to report tokens saved by not always reading it
        try:
            l3_tokens: int | None = build_context(
                slot_id, "L3", resolver=resolver, counter=counter,
                graph=graph, index=idx,
            )["tokens"]
        except Exception:
            l3_tokens = None
        run_result.functions.append({
            "slot_id": slot_id,
            "name": cf.name,
            "file": cf.file,
            "start_line": cf.start_line,
            "end_line": cf.end_line,
            "change_type": cf.change_type,
            "origin": origin,
            "origin_confidence": origin_conf,
            "origin_evidence": evidence,
            "l3_tokens": l3_tokens,
        })

        # 2. Start level from policy
        start_level = pol.choose_level(origin)

        typer.echo(
            f"  {cf.name} ({cf.file}): origin={origin}, "
            f"start={start_level}"
        )

        # 3. Escalation scan
        try:
            slot_results = escalate_scan(
                slot_id=slot_id,
                origin=origin,
                detector=detector,
                counter=counter,
                resolver=resolver,
                graph=graph,
                index=idx,
                policy=pol.levels,
                tau=pol.escalation_tau,
                max_level=pol.escalation_max_level,
                budget=effective_budget,
            )
            for sr in slot_results:
                run_result.slot_results.append(sr)
                if sr.finding["verdict"]:
                    run_result.total_findings += 1
                run_result.total_input_tokens += (
                    sr.finding["input_tokens"]
                )
                run_result.total_output_tokens += (
                    sr.finding["output_tokens"]
                )
                run_result.total_build_time_ms += sr.build_time_ms
                run_result.total_detect_time_ms += sr.detect_time_ms
        except Exception as e:
            error_msg = f"{slot_id}: {e}"
            logger.error("Scan error: %s", error_msg)
            run_result.errors.append(error_msg)
            typer.echo(
                f"  Error scanning {slot_id}: {e}", err=True
            )

    # ── Write reports ────────────────────────────────────────────
    out_dir = Path(out) if out is not None else Path("originscan_out")
    out_dir.mkdir(parents=True, exist_ok=True)

    if "json" in requested_formats:
        json_path = save_json_report(
            run_result, out_dir / "report.json"
        )
        typer.echo(f"JSON report: {json_path}")

    if "md" in requested_formats:
        md_path = save_markdown_report(
            run_result, out_dir / "report.md"
        )
        typer.echo(f"Markdown report: {md_path}")

    # If no --out was given and format includes json, also print
    # to stdout for scripting
    if out is None and "json" in requested_formats:
        typer.echo(generate_json_report(run_result))

    # ── Summary to stdout ────────────────────────────────────────
    typer.echo(
        f"\nScan complete: {len(changed_funcs)} functions, "
        f"{run_result.total_findings} finding(s), "
        f"{run_result.total_input_tokens} tokens used."
    )

    if fail_on_findings and run_result.total_findings > 0:
        raise typer.Exit(1)
    raise typer.Exit(0)


@app.command()
def comment(
    report: str = typer.Option(..., help="report.json written by scan"),
    out: str = typer.Option("comment.md", help="Where to write the comment body"),
    repo_slug: str | None = typer.Option(None, "--repo-slug", help="owner/name, for links"),
    sha: str | None = typer.Option(None, help="Head commit, for links to lines"),
    dashboard_url: str | None = typer.Option(
        None, "--dashboard-url", help="Link to this PR in the dashboard"
    ),
) -> None:
    """Render the PR bot comment (Markdown) from a scan's report.json."""
    import json
    from pathlib import Path

    from originscan.report.pr_comment import render_pr_comment

    data = json.loads(Path(report).read_text(encoding="utf-8"))
    body = render_pr_comment(data, repo=repo_slug, sha=sha, dashboard_url=dashboard_url)
    Path(out).write_text(body, encoding="utf-8")
    typer.echo(f"Comment: {out}")


@app.command()
def upload(
    report: str = typer.Option(..., help="report.json written by scan"),
    url: str = typer.Option(..., envvar="ORIGINSCAN_DASHBOARD_URL",
                            help="Dashboard base URL"),
    token: str = typer.Option(..., envvar="ORIGINSCAN_DASHBOARD_TOKEN",
                              help="Upload token (secret)"),
    repo_slug: str = typer.Option(..., "--repo-slug", help="owner/name"),
    pr: int = typer.Option(..., help="Pull request number"),
    sha: str = typer.Option(..., help="Head commit"),
    title: str = typer.Option("", help="Pull request title"),
    pr_url: str = typer.Option("", "--pr-url", help="Pull request URL"),
    author: str = typer.Option("", help="Pull request author"),
) -> None:
    """Send a scan's report to the OriginScan dashboard. Prints the PR page URL."""
    import json
    import urllib.error
    import urllib.request
    from pathlib import Path

    from originscan.report.pr_comment import summarize

    data = json.loads(Path(report).read_text(encoding="utf-8"))
    payload = {
        "repo": repo_slug, "pr_number": pr, "head_sha": sha, "pr_title": title,
        "pr_url": pr_url, "author": author, "summary": summarize(data), "report": data,
    }
    base = url.rstrip("/")
    req = urllib.request.Request(
        f"{base}/api/ingest", data=json.dumps(payload).encode("utf-8"), method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8") or "{}")
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        typer.echo(f"Upload failed: {e}", err=True)
        raise typer.Exit(1) from None
    typer.echo(body.get("url") or f"{base}/repos/{repo_slug}/pull/{pr}")


def _llm_detector(role: str, config: str | None, runs: int | None) -> Any:
    """Build the k-run agreement detector for ``scan --detector llm``."""
    from pathlib import Path

    import yaml

    from originscan.exp.agreement import AgreementDetector
    from originscan.exp.llm import LLMDetector, prepare_runtime

    if config is not None:
        cfg_path = Path(config)
    else:
        local = Path("config/experiment.yaml")
        shipped = Path(__file__).resolve().parents[3] / "config" / "experiment.yaml"
        cfg_path = local if local.exists() else shipped
    if not cfg_path.exists():
        raise FileNotFoundError(f"experiment config not found: {cfg_path}")
    prepare_runtime(Path(".env"))
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    k = runs if runs is not None else int(cfg.get("runs_per_call") or 3)
    return AgreementDetector(LLMDetector.from_config(role, cfg), k=k)


@app.command()
def context(
    function: str = typer.Option(
        ..., help="Function ID (e.g. func_name@path/to/file.c)"
    ),
    level: str = typer.Option("L1", help="Context level: L1, L2, or L3"),
    repo: str = typer.Option(".", help="Path to the repository root"),
) -> None:
    """Print the context for a function at a given level."""
    from originscan.context.builders import PathResolver, build_context
    from originscan.context.callgraph import CallGraph
    from originscan.context.index import RepoIndex

    if level not in ("L1", "L2", "L3"):
        typer.echo(
            f"Invalid level: {level}. Must be L1, L2, or L3.", err=True
        )
        raise typer.Exit(2)

    try:
        graph = None
        idx = None
        if level == "L3":
            from pathlib import Path

            idx = RepoIndex.build(Path(repo).resolve())
            graph = CallGraph.build(idx)

        ctx = build_context(
            function, level,  # type: ignore[arg-type]
            resolver=PathResolver(),
            graph=graph, index=idx,
        )
        typer.echo(ctx["text"])
        typer.echo(
            f"\n--- {ctx['tokens']} tokens, "
            f"{len(ctx['items'])} items ---"
        )
    except Exception as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(2) from e


@app.command()
def index(
    repo: str = typer.Option(".", help="Path to the repository root"),
) -> None:
    """Build or refresh the repo index."""
    from pathlib import Path

    from originscan.context.index import RepoIndex

    repo_path = Path(repo).resolve()
    typer.echo(f"Indexing {repo_path}...")

    try:
        idx = RepoIndex.build(repo_path)
        typer.echo(
            f"Done: {idx.files_parsed} files, "
            f"{len(idx.all_symbols)} symbols indexed."
        )
        if idx.files_failed > 0:
            typer.echo(
                f"  ({idx.files_failed} files failed to parse)"
            )
    except Exception as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(2) from e


if __name__ == "__main__":
    app()
