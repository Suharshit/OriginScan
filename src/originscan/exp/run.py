"""Experiment runner: version x detector x level x run (k = 3) into the results grid.

One command turns ``slots.csv`` into ``data/grid/<run_id>.parquet``:

    python -m originscan.exp.run --detector cheap
    python -m originscan.exp.run --detector fake            # dry run, no API calls
    python -m originscan.exp.run --detector cheap --run-id <id>   # resume

- One ``CallRecord`` row per detector call; labels stay out (joined later).
- Context is built once per (version, level) with P4's ``build_context`` and our
  ``CorpusResolver``, then sent to every detector k times.
- **Resume:** rerunning with the same ``--run-id`` keeps rows whose status is final
  (ok, parse_error, too_large) and retries the rest. Retries read the reply cache
  first, so nothing is paid for twice.
- Failures are rows with a ``status``, never a crash. A daily-quota error stops the
  run cleanly (the grid is saved and the manifest says why); resume the next day.
- A manifest ``<run_id>.manifest.json`` sits next to the grid: git commit, config
  hash, model IDs, prompt versions, caps, tokenizer, levels, k, seed, counts.

Repos: each ``(repo, commit)`` is checked out as a git worktree
``<repos>/<owner>__<name>@<sha12>`` from the clone ``<repos>/<owner>__<name>``, so
human-pre (parent commit) and human-post / AI (fixing commit) get their own tree.

P4's ``runner.run_experiment`` takes one index and call graph for every slot; the
grid spans many repos and two commits per slot, so this runner calls
``build_context`` itself (same arguments) instead of wrapping it.

Phase 5 (P5-03).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Protocol

from originscan.context.builders import build_context
from originscan.context.callgraph import CallGraph
from originscan.context.index import RepoIndex
from originscan.context.tokens import create_counter
from originscan.detectors import FakeDetector
from originscan.exp.corpus import CorpusResolver, SlotRow, VersionSource, read_slots, read_split
from originscan.exp.grid import (
    FINAL_STATUSES,
    STATUS_CONTEXT_ERROR,
    CallRecord,
    call_key,
    read_grid,
    write_grid,
)
from originscan.exp.llm import (
    PROMPT_VERSION,
    STATUS_OK,
    LLMCall,
    LLMDetector,
    QuotaExhaustedError,
    prepare_runtime,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

    from originscan.context.tokens import TokenCounter
    from originscan.exp.corpus import Split
    from originscan.interfaces import Context, Level

LEVELS: tuple[Level, ...] = ("L1", "L2", "L3")
REPO_ROOT = Path(__file__).resolve().parents[3]


class GridDetector(Protocol):
    """What the runner needs from a detector (``LLMDetector`` fits)."""

    name: str
    model_id: str

    def call(self, ctx: Context, run: int) -> LLMCall: ...


@dataclass
class FakeGridDetector:
    """P4's deterministic ``FakeDetector`` as a grid detector: dry runs, no API calls."""

    name: str = "fake"
    model_id: str = "fake"
    provider: str = "fake"
    _fake: FakeDetector = field(default_factory=FakeDetector)

    def call(self, ctx: Context, run: int) -> LLMCall:
        f = self._fake.run(ctx, run)
        return LLMCall(f, True, STATUS_OK, f["input_tokens"], f["output_tokens"], 0.0, False,
                       None, None, model_id=self.model_id, provider=self.provider,
                       prompt_version="fake")


# ---------------------------------------------------------------------------
# Repo checkouts
# ---------------------------------------------------------------------------


def repo_dir_name(repo: str) -> str:
    """``owner/name`` -> ``owner__name`` (the clone folder under ``paths.repos``)."""
    owner, name = repo.split("/")
    return f"{owner}__{name}"


def _git(cwd: Path, *args: str) -> str:
    out = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True,
                         check=False)
    if out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} in {cwd}: {out.stderr.strip()}")
    return out.stdout.strip()


@dataclass
class GitCheckouts:
    """``(repo, commit) -> tree on disk``, as one detached worktree per commit."""

    repos_dir: Path

    def __call__(self, repo: str, commit: str) -> Path:
        base = self.repos_dir / repo_dir_name(repo)
        if not (base / ".git").exists():
            raise FileNotFoundError(f"no clone of {repo} at {base} (see P2-02)")
        tree = self.repos_dir / f"{repo_dir_name(repo)}@{commit[:12]}"
        if not tree.exists():
            _git(base, "worktree", "add", "--detach", str(tree.resolve()), commit)
        head = _git(tree, "rev-parse", "HEAD")
        if head != commit:
            raise RuntimeError(f"{tree} is at {head}, expected {commit}")
        return tree


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RunMeta:
    run_id: str
    git_commit: str
    config_hash: str


@dataclass
class RunSummary:
    run_id: str
    grid_path: Path
    rows: int = 0
    kept: int = 0
    """Final rows found on resume and not redone."""
    new: int = 0
    stopped: str | None = None
    statuses: Counter[str] = field(default_factory=Counter)
    errors: list[dict[str, str]] = field(default_factory=list)


def run_grid(
    slots: Sequence[SlotRow],
    detectors: Sequence[GridDetector],
    *,
    split: Mapping[str, Split],
    checkout: Callable[[str, str], Path],
    data_dir: Path,
    grid_path: Path,
    meta: RunMeta,
    counter: TokenCounter,
    caps: Mapping[str, int],
    levels: Sequence[Level] = LEVELS,
    runs: int = 3,
    workers: int = 1,
    flush_every: int = 25,
    prices: Mapping[str, tuple[float, float]] | None = None,
    log: Callable[[str], None] = print,
) -> RunSummary:
    """Fill the grid for *slots*; see the module docstring.

    *prices* maps detector name to (USD per 1M input tokens, per 1M output tokens);
    missing means free (every model in config/experiment.yaml is on a free tier).
    """
    names = [d.name for d in detectors]
    if len(set(names)) != len(names):
        raise ValueError(f"detector names must be unique: {names}")
    missing = sorted({s.repo for s in slots} - set(split))
    if missing:
        raise ValueError(f"repos not in split.csv: {missing}")

    summary = RunSummary(meta.run_id, grid_path)
    kept: list[CallRecord] = []
    if grid_path.exists():
        kept = [r for r in read_grid(grid_path) if r.status in FINAL_STATUSES]
    done = {call_key(r) for r in kept}
    summary.kept = len(kept)
    new: list[CallRecord] = []
    unflushed = 0

    def flush() -> None:
        write_grid([*kept, *new], grid_path)

    order = sorted(slots, key=lambda s: (s.repo, s.commit, s.version_id))
    base_graphs: dict[tuple[str, str], tuple[RepoIndex, CallGraph]] = {}
    pool = ThreadPoolExecutor(max_workers=max(1, workers))
    try:
        for slot in order:
            todo = {
                level: [(d, r) for d in detectors for r in range(1, runs + 1)
                        if (slot.version_id, d.name, level, r) not in done]
                for level in levels
            }
            todo = {lv: calls for lv, calls in todo.items() if calls}
            if not todo:
                continue

            def record(level: Level, det: GridDetector, run: int, tokens: int,
                       call: LLMCall | None, status: str, slot: SlotRow = slot) -> None:
                nonlocal unflushed
                rec = _record(slot, split[slot.repo], level, tokens, det, run, call,
                              status, meta, prices or {})
                new.append(rec)
                summary.statuses[rec.status] += 1
                unflushed += 1
                if unflushed >= flush_every:
                    flush()
                    unflushed = 0

            try:
                tree = checkout(slot.repo, slot.commit)
                version = _version_source(slot, tree, data_dir)
            except Exception as exc:
                _note(summary, slot.version_id, "*", exc, log)
                for level, calls in todo.items():
                    for det, run in calls:
                        record(level, det, run, 0, None, STATUS_CONTEXT_ERROR)
                continue

            with CorpusResolver({slot.version_id: version}) as resolver:
                futures: list[tuple[Level, GridDetector, int, int, Future[LLMCall]]] = []
                for level, calls in todo.items():
                    try:
                        ctx = _context(slot, level, resolver, tree, counter, caps,
                                       base_graphs)
                    except Exception as exc:
                        _note(summary, slot.version_id, level, exc, log)
                        for det, run in calls:
                            record(level, det, run, 0, None, STATUS_CONTEXT_ERROR)
                        continue
                    for det, run in calls:
                        futures.append((level, det, run, ctx["tokens"],
                                        pool.submit(det.call, ctx, run)))
                for level, det, run, tokens, fut in futures:
                    try:
                        call = fut.result()
                    except QuotaExhaustedError as exc:
                        summary.stopped = f"quota: {exc}"
                        for *_, other in futures:
                            other.cancel()
                        break
                    record(level, det, run, tokens, call, call.status)
            if summary.stopped:
                log(f"stopped: {summary.stopped}")
                break
            log(f"{slot.version_id}: {sum(len(c) for c in todo.values())} calls")
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
        flush()

    summary.new = len(new)
    summary.rows = len(kept) + len(new)
    return summary


def _version_source(slot: SlotRow, tree: Path, data_dir: Path) -> VersionSource:
    source = tree / slot.file
    if not source.is_file():
        raise FileNotFoundError(f"{slot.file} not found in {tree}")
    body = (data_dir / slot.code_path).read_text(encoding="utf-8") if slot.origin == "ai" else None
    return VersionSource(slot.origin, slot.function, slot.file, source, ai_body=body)


def _context(slot: SlotRow, level: Level, resolver: CorpusResolver, tree: Path,
             counter: TokenCounter, caps: Mapping[str, int],
             base_graphs: dict[tuple[str, str], tuple[RepoIndex, CallGraph]]) -> Context:
    index = graph = None
    if level == "L3":
        key = (slot.repo, slot.commit)
        if key not in base_graphs:
            base_graphs.clear()  # slots are sorted by (repo, commit): keep one in memory
            idx = RepoIndex.build(tree, commit=slot.commit)
            base_graphs[key] = (idx, CallGraph.build(idx))
        index, graph = resolver.graphs_for(slot.version_id, *base_graphs[key])
    return build_context(slot.version_id, level, resolver=resolver, counter=counter,
                         caps=dict(caps), index=index, graph=graph)


def _record(slot: SlotRow, split: Split, level: Level, tokens: int, det: GridDetector,
            run: int, call: LLMCall | None, status: str, meta: RunMeta,
            prices: Mapping[str, tuple[float, float]]) -> CallRecord:
    f = call.finding if call is not None else None
    cost = None
    if call is not None and call.input_tokens is not None:
        p_in, p_out = prices.get(det.name, (0.0, 0.0))
        cost = (call.input_tokens * p_in + (call.output_tokens or 0) * p_out) / 1e6
    return CallRecord(
        slot_id=slot.slot_id, version_id=slot.version_id, origin=slot.origin,
        generator=slot.generator, repo=slot.repo, file=slot.file, function=slot.function,
        split=split, level=level, context_tokens=tokens, detector=det.name,
        model_id=call.model_id if call is not None else det.model_id,
        prompt_version=call.prompt_version if call is not None else "",
        run=run,
        pred_vulnerable=f["verdict"] if f else None, pred_cwe=f["cwe"] if f else None,
        pred_line=f["line"] if f else None, confidence=f["confidence"] if f else None,
        parse_ok=call.parse_ok if call is not None else False,
        input_tokens=call.input_tokens if call is not None else None,
        output_tokens=call.output_tokens if call is not None else None,
        latency_ms=call.latency_ms if call is not None else None,
        cost_usd=cost, status=status, run_id=meta.run_id, git_commit=meta.git_commit,
        config_hash=meta.config_hash,
        timestamp=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


def _note(summary: RunSummary, version_id: str, level: str, exc: Exception,
          log: Callable[[str], None]) -> None:
    msg = f"{type(exc).__name__}: {str(exc)[:300]}"
    summary.errors.append({"version_id": version_id, "level": level, "error": msg})
    log(f"{version_id} {level}: {msg}")


# ---------------------------------------------------------------------------
# Manifest, config hash, git commit
# ---------------------------------------------------------------------------


def config_hash(cfg: Mapping[str, Any], run_settings: Mapping[str, Any]) -> str:
    """First 12 hex of SHA-256 over the parsed config plus this run's settings."""
    blob = json.dumps({"config": cfg, "run": run_settings}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def git_commit(repo: Path = REPO_ROOT) -> str:
    """HEAD of this repo, with ``-dirty`` if tracked files have changes."""
    try:
        head = _git(repo, "rev-parse", "HEAD")
        dirty = _git(repo, "status", "--porcelain", "--untracked-files=no")
    except (RuntimeError, OSError):
        return "unknown"
    return head + ("-dirty" if dirty else "")


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_manifest(path: Path, data: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True, default=str) + "\n",
                   encoding="utf-8")
    tmp.replace(path)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_detectors(names: Iterable[str], cfg: Mapping[str, Any],
                    env: Mapping[str, str] | None = None) -> list[GridDetector]:
    out: list[GridDetector] = []
    for name in names:
        out.append(FakeGridDetector() if name == "fake"
                   else LLMDetector.from_config(name, cfg, env=env))
    return out


def _default_workers(names: Sequence[str], cfg: Mapping[str, Any]) -> int:
    dets = cfg.get("detectors") or {}
    return max([int(((dets.get(n) or {}).get("serve") or {}).get("concurrency") or 1)
                for n in names] or [1])


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    import yaml

    ap = argparse.ArgumentParser(prog="python -m originscan.exp.run", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=Path, default=Path("config/experiment.yaml"))
    ap.add_argument("--detector", action="append", required=True,
                    help="detector role from config (cheap, strong) or 'fake'; repeatable")
    ap.add_argument("--levels", nargs="+", default=list(LEVELS), choices=LEVELS)
    ap.add_argument("--runs", type=int, default=None, help="k (default: runs_per_call)")
    ap.add_argument("--run-id", default=None, help="reuse an existing id to resume")
    ap.add_argument("--variants", nargs="+", default=None,
                    help="only these variants, e.g. human-pre human-post")
    ap.add_argument("--split", choices=("dev", "test"), default=None)
    ap.add_argument("--limit", type=int, default=None, help="first N slot_ids only")
    ap.add_argument("--workers", type=int, default=None,
                    help="parallel calls (default: detectors.<role>.serve.concurrency or 1)")
    args = ap.parse_args(argv)
    if env is None:
        prepare_runtime(Path(".env"))

    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    paths = cfg["paths"]
    runs = args.runs or int(cfg.get("runs_per_call") or 3)
    split = read_split(Path(paths["split"]))
    slots = read_slots(Path(paths["slots"]))
    if args.variants:
        slots = [s for s in slots if s.variant in set(args.variants)]
    if args.split:
        slots = [s for s in slots if split.get(s.repo) == args.split]
    if args.limit is not None:
        keep = sorted({s.slot_id for s in slots})[: args.limit]
        slots = [s for s in slots if s.slot_id in set(keep)]

    detectors = build_detectors(args.detector, cfg, env=env)
    counter = create_counter(cfg.get("tokenizer") or "cl100k_base")
    caps = {k: int(v) for k, v in (cfg.get("caps") or {}).items()}
    settings = {
        "detectors": {d.name: d.model_id for d in detectors},
        "levels": list(args.levels), "runs": runs, "tokenizer": counter.name,
    }
    chash = config_hash(cfg, settings)
    run_id = args.run_id or f"{time.strftime('%Y%m%d-%H%M%S')}-{'-'.join(args.detector)}"
    grid_dir = Path(paths["grid_dir"])
    grid_path = grid_dir / f"{run_id}.parquet"
    manifest_path = grid_dir / f"{run_id}.manifest.json"

    if manifest_path.exists():
        old = json.loads(manifest_path.read_text(encoding="utf-8"))
        if old.get("config_hash") != chash:
            print(f"run {run_id} was made with config {old.get('config_hash')}, now {chash}. "
                  "Start a new run id instead of mixing settings in one grid.", file=sys.stderr)
            return 2

    commit = git_commit()
    manifest: dict[str, Any] = {
        "run_id": run_id, "git_commit": commit, "config_hash": chash,
        "config_file": str(args.config), "started": datetime.now(UTC).isoformat(),
        "detectors": {
            d.name: {"model_id": d.model_id,
                     "provider": getattr(d, "provider", None),
                     "prompt_version": "fake" if d.name == "fake" else PROMPT_VERSION,
                     "temperature": getattr(d, "temperature", None)}
            for d in detectors
        },
        "caps": caps, "tokenizer": counter.name, "levels": list(args.levels), "runs": runs,
        "seed": None,  # sampling is not seeded; k runs at a fixed temperature instead
        "workers": args.workers or _default_workers(args.detector, cfg),
        "slots_file": paths["slots"], "slots_sha256": file_sha256(Path(paths["slots"])),
        "split_sha256": file_sha256(Path(paths["split"])),
        "versions": len(slots), "status": "running",
    }
    write_manifest(manifest_path, manifest)

    data_dir = Path(paths.get("bodies", "data/bodies")).parent
    summary = run_grid(
        slots, detectors, split=split, checkout=GitCheckouts(Path(paths["repos"])),
        data_dir=data_dir, grid_path=grid_path, meta=RunMeta(run_id, commit, chash),
        counter=counter, caps=caps, levels=args.levels, runs=runs,
        workers=manifest["workers"],
    )
    manifest.update({
        "finished": datetime.now(UTC).isoformat(),
        "status": "stopped" if summary.stopped else "complete",
        "stopped_reason": summary.stopped, "rows": summary.rows,
        "rows_kept_on_resume": summary.kept, "rows_new": summary.new,
        "statuses_new": dict(summary.statuses), "errors": summary.errors[:200],
        "expected_rows": len(slots) * len(detectors) * len(args.levels) * runs,
    })
    write_manifest(manifest_path, manifest)
    print(f"{run_id}: {summary.rows}/{manifest['expected_rows']} rows "
          f"({summary.new} new, {summary.kept} kept) -> {grid_path}")
    print(f"statuses (new rows): {dict(summary.statuses)}")
    return 1 if summary.stopped else 0


if __name__ == "__main__":
    raise SystemExit(main())
