"""Join labels to the results grid by version_id.

Labels never live in the grid (docs/data-model.md). They come from:
- **human versions, by construction:** ``human-pre`` (before the fix) is vulnerable with
  the slot's CWE; ``human-post`` (after the fix) is safe;
- **AI versions:** ``labels.csv`` (P3, or plan B) and, if given, a provisional file
  such as ``data/labels_provisional.csv``. ``labels.csv`` wins when both have a row.

A version with no label is reported, never guessed.

    python analysis/join_labels.py --grid data/grid/<run_id>.parquet
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

import pandas as pd

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

LABEL_COLUMNS = ("version_id", "label_vulnerable", "label_cwe", "label_source")


@dataclass(frozen=True)
class Label:
    vulnerable: bool
    cwe: str | None
    source: str


def by_construction(slots: Iterable[Mapping[str, str]]) -> dict[str, Label]:
    """Labels for human versions: pre = vulnerable (slot CWE), post = safe."""
    out: dict[str, Label] = {}
    for s in slots:
        variant = s["version_id"].split(".", 1)[1]
        if variant == "human-pre":
            out[s["version_id"]] = Label(True, s.get("cwe") or None, "construction")
        elif variant == "human-post":
            out[s["version_id"]] = Label(False, None, "construction")
    return out


def read_labels(path: Path) -> dict[str, Label]:
    """Read a labels file with LABEL_COLUMNS; label_vulnerable is true/false/1/0."""
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if tuple(reader.fieldnames or ()) != LABEL_COLUMNS:
            raise ValueError(f"{path}: expected columns {LABEL_COLUMNS}")
        out: dict[str, Label] = {}
        for row in reader:
            raw = row["label_vulnerable"].strip().lower()
            if raw not in ("true", "false", "1", "0"):
                raise ValueError(f"{path}: bad label_vulnerable {raw!r} for {row['version_id']}")
            out[row["version_id"]] = Label(raw in ("true", "1"), row["label_cwe"] or None,
                                           row["label_source"] or path.stem)
        return out


def all_labels(slots_path: Path, labels_path: Path | None = None,
               provisional_path: Path | None = None) -> dict[str, Label]:
    with slots_path.open(newline="", encoding="utf-8") as f:
        labels = by_construction(csv.DictReader(f))
    for path in (provisional_path, labels_path):  # later wins
        if path is not None and path.exists():
            labels.update(read_labels(path))
    return labels


def join(grid: pd.DataFrame, labels: Mapping[str, Label]) -> pd.DataFrame:
    """Grid rows plus label_vulnerable, label_cwe, label_source (NaN if unlabelled)."""
    lab = pd.DataFrame(
        [(v, lb.vulnerable, lb.cwe, lb.source) for v, lb in labels.items()],
        columns=list(LABEL_COLUMNS),
    )
    return grid.merge(lab, on="version_id", how="left")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--grid", type=Path, required=True)
    ap.add_argument("--slots", type=Path, default=Path("data/slots.csv"))
    ap.add_argument("--labels", type=Path, default=Path("data/labels.csv"))
    ap.add_argument("--provisional", type=Path, default=Path("data/labels_provisional.csv"))
    ap.add_argument("--out", type=Path, default=None, help="default: <grid>.labelled.parquet")
    args = ap.parse_args(argv)

    joined = join(pd.read_parquet(args.grid),
                  all_labels(args.slots, args.labels, args.provisional))
    missing = sorted(joined.loc[joined.label_vulnerable.isna(), "version_id"].unique())
    out = args.out or args.grid.with_suffix(".labelled.parquet")
    joined.to_parquet(out, index=False)
    print(f"{len(joined)} rows -> {out}; unlabelled versions: {len(missing)}")
    for v in missing:
        print(f"  no label: {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
