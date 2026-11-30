"""Clone the demo repos and check out each slot's fixing commit and its parent (P2-02).

For every repo in data/demo_slots.csv:
- clone it once to data/repos/<owner>__<name>/ (partial clone: no file contents until a
  commit is checked out, so it is fast even for big histories);
- for each slot, find the fixing commit (SecRepoBench) and its first parent, and check
  both out as worktrees data/repos/<owner>__<name>@<sha12>/ (the layout exp/run.py uses).

Writes data/demo_commits.csv (slot_id, repo, fixing_commit, parent_commit) and prints a
Markdown table for the PR. Safe to rerun: existing clones and worktrees are reused.

    python scripts/clone_demo_repos.py
"""

from __future__ import annotations

import argparse
import csv
import subprocess
from pathlib import Path

import pandas as pd

from originscan.exp.corpus import normalize_repo
from originscan.exp.run import GitCheckouts, repo_dir_name

COLUMNS = ("slot_id", "repo", "fixing_commit", "parent_commit")


def git(cwd: Path | None, *args: str) -> str:
    cmd = ["git", *(["-C", str(cwd)] if cwd else []), *args]
    out = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if out.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd)}: {out.stderr.strip()}")
    return out.stdout.strip()


def has_commit(clone: Path, sha: str) -> bool:
    return subprocess.run(["git", "-C", str(clone), "cat-file", "-e", f"{sha}^{{commit}}"],
                          capture_output=True, check=False).returncode == 0


def ensure_clone(url: str, clone: Path) -> None:
    if (clone / ".git").exists():
        return
    clone.parent.mkdir(parents=True, exist_ok=True)
    print(f"cloning {url} -> {clone}")
    git(None, "clone", "--filter=blob:none", "--no-checkout", url, str(clone))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--slots", type=Path, default=Path("data/demo_slots.csv"))
    ap.add_argument("--tasks", type=Path,
                    default=Path("data/raw/secrepobench/code_completion.parquet"))
    ap.add_argument("--repos", type=Path, default=Path("data/repos"))
    ap.add_argument("--out", type=Path, default=Path("data/demo_commits.csv"))
    args = ap.parse_args(argv)

    tasks = pd.read_parquet(args.tasks).set_index("id")
    with args.slots.open(newline="", encoding="utf-8") as f:
        slots = list(csv.DictReader(f))

    checkout = GitCheckouts(args.repos)
    rows: list[dict[str, str]] = []
    for s in slots:
        task = tasks.loc[s["task_id"]]
        repo = normalize_repo(task.repo_addr)
        if repo != s["repo"]:
            raise ValueError(f"task {s['task_id']}: repo {repo} != {s['repo']}")
        clone = args.repos / repo_dir_name(repo)
        ensure_clone(task.repo_addr, clone)
        fixing = task.fixing_commit
        if not has_commit(clone, fixing):
            git(clone, "fetch", "--filter=blob:none", "origin", fixing)
        parent = git(clone, "rev-parse", f"{fixing}^")
        for sha in (parent, fixing):
            tree = checkout(repo, sha)
            if not (tree / s["file"]).is_file():
                raise FileNotFoundError(f"{s['file']} missing in {tree}")
        rows.append({"slot_id": f"srb-{s['task_id']}", "repo": repo,
                     "fixing_commit": fixing, "parent_commit": parent})
        print(f"srb-{s['task_id']}: {repo} fix {fixing[:12]} parent {parent[:12]}")

    with args.out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    print("\n| slot | repo | fixing commit | parent commit |\n| --- | --- | --- | --- |")
    for r in rows:
        print(f"| {r['slot_id']} | {r['repo']} | `{r['fixing_commit'][:12]}` "
              f"| `{r['parent_commit'][:12]}` |")
    print(f"\n{len(rows)} slots -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
