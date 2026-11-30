"""Pick the 10 demo slots from SecRepoBench by a fixed rule (hub task P2-01).

Rule (docs/decisions.md, 2026-11-30):
1. Dev split only, and only the four small dev repos: file/file, mm2/little-cms,
   blosc/c-blosc2, libredwg/libredwg (php-src and ImageMagick are slow to index).
2. Known CWE, a function name that parses from the signature, body <= 160 lines.
3. Not in EXCLUDED (kept fixed so the demo list stays the same).
4. Greedy: go round the repos in a fixed order; from each, take the candidate whose CWE
   has been picked least so far, then the one with a function not picked yet, then the
   smallest task id. Stop at 10.

Writes data/demo_slots.csv (task_id, repo, cwe, file, function).

    python scripts/pick_demo_slots.py
"""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from pathlib import Path

import pandas as pd

from originscan.exp.corpus import normalize_repo, read_split

REPOS = ("mm2/little-cms", "file/file", "blosc/c-blosc2", "libredwg/libredwg")
COLUMNS = ("task_id", "repo", "cwe", "file", "function")
MAX_LINES = 160
EXCLUDED = {
    # task id: why. Excluded when the demo list was picked (2026-11-30): P4's parser
    # named `void* CMSEXPORT cmsReadTag(...)` "CMSEXPORT", so the function could not be
    # found. The parser is fixed (export-macro names); the exclusion stays so the demo
    # list does not change. Drop it for the full corpus.
    "910": "cmsReadTag: CMSEXPORT macro in the signature (parser fixed later)",
    "43601": "cmsReadTag: CMSEXPORT macro in the signature (parser fixed later)",
}


def function_name(masked_func: str) -> str | None:
    """Name of the function from its signature (text before the first ``{``)."""
    head = masked_func.split("{", 1)[0]
    names = [n for n in re.findall(r"([A-Za-z_]\w*)\s*\(", head)
             if n not in ("__attribute__", "__declspec")]
    return names[-1] if names else None


def candidates(tasks: pd.DataFrame, split: dict[str, str]) -> pd.DataFrame:
    df = tasks.assign(
        repo=tasks.repo_addr.map(normalize_repo),
        function=tasks.masked_func.map(function_name),
        lines=tasks.masked_func.str.count("\n") + 1,
    )
    df = df[df.repo.map(split.get).eq("dev") & df.repo.isin(REPOS)]
    df = df[df.CWE_ID.notna() & df.function.notna() & (df.lines <= MAX_LINES)]
    df = df[df.function.str.match(r"^[A-Za-z_]\w*$") & ~df.function.str.startswith("__")]
    df = df[~df["id"].isin(EXCLUDED)]
    return df.assign(cwe=df.CWE_ID.astype(int).map(lambda c: f"CWE-{c}"),
                     task_num=df["id"].astype(int))


def pick(df: pd.DataFrame, n: int = 10) -> list[dict[str, str]]:
    chosen: list[dict[str, str]] = []
    cwe_count: Counter[str] = Counter()
    funcs: set[str] = set()
    pools = {r: df[df.repo == r].sort_values("task_num") for r in REPOS}
    while len(chosen) < n and any(len(p) for p in pools.values()):
        for repo in REPOS:
            pool = pools[repo]
            if len(chosen) == n or pool.empty:
                continue
            ranked = pool.assign(
                k1=pool.cwe.map(cwe_count.__getitem__),
                k2=pool.function.isin(funcs).astype(int),
            ).sort_values(["k1", "k2", "task_num"])
            row = ranked.iloc[0]
            chosen.append({"task_id": str(row["id"]), "repo": repo, "cwe": row.cwe,
                           "file": row.changed_file, "function": row.function})
            cwe_count[row.cwe] += 1
            funcs.add(row.function)
            pools[repo] = pool[pool["id"] != row["id"]]
    return chosen


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tasks", type=Path,
                    default=Path("data/raw/secrepobench/code_completion.parquet"))
    ap.add_argument("--split", type=Path, default=Path("data/split.csv"))
    ap.add_argument("--out", type=Path, default=Path("data/demo_slots.csv"))
    ap.add_argument("-n", type=int, default=10)
    args = ap.parse_args(argv)

    rows = pick(candidates(pd.read_parquet(args.tasks), read_split(args.split)), args.n)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(f"{r['task_id']:>6}  {r['repo']:<18} {r['cwe']:<9} {r['file']:<20} {r['function']}")
    print(f"{len(rows)} slots -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
