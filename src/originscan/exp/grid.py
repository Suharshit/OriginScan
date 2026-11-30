"""CallRecord (one results-grid row per detector call), Parquet writer,
resume support and the completeness check.

Labels are never stored in the grid; they are joined later by version_id.

Phase 1 (CallRecord) and Phase 5 (writer, resume, check).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Iterable
    from pathlib import Path

    from originscan.exp.corpus import Split
    from originscan.interfaces import Level, Origin


@dataclass(frozen=True, slots=True)
class CallRecord:
    """One grid row. Fields and order match docs/data-model.md exactly.

    Prediction and usage fields are None when the call failed or the reply
    did not parse; ``status`` and ``parse_ok`` say which.
    """

    slot_id: str
    version_id: str
    origin: Origin
    generator: str | None
    """None for human versions."""
    repo: str
    """Lowercase owner/name, as in slots.csv and split.csv."""
    file: str
    function: str
    split: Split
    level: Level
    context_tokens: int
    detector: str
    model_id: str
    prompt_version: str
    run: int
    pred_vulnerable: bool | None
    pred_cwe: str | None
    pred_line: int | None
    confidence: float | None
    parse_ok: bool
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: float | None
    cost_usd: float | None
    status: str
    run_id: str
    git_commit: str
    config_hash: str
    timestamp: str
    """ISO 8601, UTC."""


GRID_COLUMNS: tuple[str, ...] = tuple(f.name for f in fields(CallRecord))
"""Grid column names in order."""

CALL_KEY: tuple[str, ...] = ("version_id", "detector", "level", "run")
"""Columns that identify one call (resume and completeness check)."""

# ---------------------------------------------------------------------------
# Parquet writer and reader (Phase 5)
# ---------------------------------------------------------------------------

STATUS_CONTEXT_ERROR = "context_error"
"""build_context failed for this (version, level); no detector call was made."""

FINAL_STATUSES = frozenset({"ok", "parse_error", "too_large"})
"""Rows with these statuses are kept on resume. Others (``error``,
``context_error``) are retried; a retry reads the reply cache first, so a call that
already succeeded is never paid for twice."""

_ARROW_TYPES = {
    "context_tokens": "int64", "run": "int64", "pred_line": "int64",
    "input_tokens": "int64", "output_tokens": "int64",
    "pred_vulnerable": "bool_", "parse_ok": "bool_",
    "confidence": "float64", "latency_ms": "float64", "cost_usd": "float64",
}


def grid_schema() -> Any:
    """Fixed Arrow schema, so a column that is all null still has its real type."""
    import pyarrow as pa

    return pa.schema([
        (name, getattr(pa, _ARROW_TYPES.get(name, "string"))()) for name in GRID_COLUMNS
    ])


def write_grid(records: Iterable[CallRecord], path: Path) -> None:
    """Write *records* to *path* atomically, sorted by the call key."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    rows = sorted(records, key=lambda r: (r.version_id, r.detector, r.level, r.run))
    table = pa.Table.from_pylist([asdict(r) for r in rows], schema=grid_schema())
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    pq.write_table(table, tmp)
    tmp.replace(path)


def read_grid(path: Path) -> list[CallRecord]:
    """Read a grid file written by :func:`write_grid` back into CallRecords."""
    import pyarrow.parquet as pq

    table = pq.read_table(path)
    if tuple(table.column_names) != GRID_COLUMNS:
        raise ValueError(f"{path}: columns do not match CallRecord")
    return [CallRecord(**row) for row in table.to_pylist()]


def call_key(record: CallRecord) -> tuple[str, str, str, int]:
    return (record.version_id, record.detector, record.level, record.run)
