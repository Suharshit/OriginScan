"""Write the human-pre and human-post rows of slots.csv and their bodies (P5-02).

Inputs: data/demo_slots.csv (P2-01: task_id, repo, cwe, file, function) and
data/demo_commits.csv (P2-02: slot_id, repo, fixing_commit, parent_commit), with the
worktrees made by scripts/clone_demo_repos.py.

For each slot:
- human-pre  = the function at the parent commit  -> data/bodies/<slot_id>/human-pre.c
- human-post = the function at the fixing commit  -> data/bodies/<slot_id>/human-post.c
Bodies are the ``{...}`` block only (docs/data-model.md), LF line endings.

AI rows already in slots.csv (written by exp/generate.py) are kept. The result is checked
with corpus.read_slots before it replaces the old file.

    python scripts/make_slots.py
"""

from __future__ import annotations

import argparse
import csv
from pathlib import Path

from originscan.exp.corpus import SLOT_COLUMNS, extract_body, read_slots
from originscan.exp.run import GitCheckouts

CWE_FAMILY = {
    "CWE-119": "memory", "CWE-120": "memory", "CWE-121": "memory", "CWE-122": "memory",
    "CWE-125": "memory", "CWE-129": "memory", "CWE-787": "memory", "CWE-1284": "memory",
    "CWE-416": "lifetime", "CWE-590": "lifetime", "CWE-415": "lifetime",
    "CWE-457": "init", "CWE-908": "init",
    "CWE-476": "null", "CWE-190": "integer", "CWE-191": "integer", "CWE-369": "arith",
}
"""Coarse CWE family for P-Origin per family (Phase 6). Unknown CWEs get ``other``."""


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def build_rows(slots: list[dict[str, str]], commits: dict[str, dict[str, str]],
               checkout: GitCheckouts, data_dir: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for s in slots:
        slot_id = f"srb-{s['task_id']}"
        c = commits[slot_id]
        if c["repo"] != s["repo"]:
            raise ValueError(f"{slot_id}: repo mismatch {c['repo']} != {s['repo']}")
        bodies = {}
        for variant, sha in (("human-pre", c["parent_commit"]),
                             ("human-post", c["fixing_commit"])):
            source = (checkout(s["repo"], sha) / s["file"]).read_bytes()
            bodies[variant] = extract_body(source, s["file"], s["function"])
            rel = f"bodies/{slot_id}/{variant}.c"
            out = data_dir / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(bodies[variant] + "\n", encoding="utf-8", newline="\n")
            rows.append({
                "slot_id": slot_id, "version_id": f"{slot_id}.{variant}", "origin": "human",
                "generator": "", "repo": s["repo"], "commit": sha, "file": s["file"],
                "function": s["function"], "cwe": s["cwe"],
                "cwe_family": CWE_FAMILY.get(s["cwe"], "other"), "code_path": rel,
            })
        if bodies["human-pre"] == bodies["human-post"]:
            print(f"warning: {slot_id}: {s['function']} is the same before and after the fix")
    return rows


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--demo-slots", type=Path, default=Path("data/demo_slots.csv"))
    ap.add_argument("--commits", type=Path, default=Path("data/demo_commits.csv"))
    ap.add_argument("--repos", type=Path, default=Path("data/repos"))
    ap.add_argument("--data", type=Path, default=Path("data"))
    ap.add_argument("--out", type=Path, default=Path("data/slots.csv"))
    args = ap.parse_args(argv)

    commits = {r["slot_id"]: r for r in read_csv(args.commits)}
    human = build_rows(read_csv(args.demo_slots), commits, GitCheckouts(args.repos), args.data)
    ai = [r for r in read_csv(args.out) if r["origin"] == "ai"] if args.out.exists() else []
    rows = sorted(human + ai, key=lambda r: (r["slot_id"], r["version_id"]))

    tmp = args.out.with_name(args.out.name + ".tmp")
    with tmp.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=SLOT_COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    read_slots(tmp)  # raises if any row breaks docs/data-model.md
    tmp.replace(args.out)
    print(f"{len(human)} human rows, {len(ai)} AI rows kept -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
