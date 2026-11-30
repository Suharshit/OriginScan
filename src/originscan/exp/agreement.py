"""k-run agreement detector: the D2 detector as one ``DetectorAdapter`` (P5-06).

``AgreementDetector.run(ctx, run)`` calls the wrapped detector k times (runs 1..k, the
same run numbers and therefore the same reply cache as the results grid) and returns
one ``Finding``:

- **verdict:** the majority of the runs that gave an answer; a tie is ``True`` (flag it
  for review: a scanner should not drop a split decision);
- **confidence:** runs agreeing with that verdict ÷ k. Failed or unparsable runs count
  as not agreeing, so they lower confidence. With k = 3 the values are 1.0, 0.67, 0.33
  or 0.0; policy ``tau`` 0.7 therefore escalates on any disagreement (P-Conf);
- **cwe / line:** the most common among the majority runs (ties: the earliest run);
- **tokens:** summed over the k calls (what the scan actually spent).

Each failed or unparsable run is logged as a warning (run number, status, error or the
start of the reply), so a CI log shows why the confidence in a PR comment is low.

The ``run`` argument from the caller is ignored on purpose: the escalation loop numbers
its steps across levels, but the cache must see runs 1..k at every level.
"""

from __future__ import annotations

import logging
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING, TypeVar

from originscan.interfaces import Finding

if TYPE_CHECKING:
    from originscan.exp.llm import LLMCall
    from originscan.exp.run import GridDetector
    from originscan.interfaces import Context


T = TypeVar("T")

logger = logging.getLogger(__name__)


@dataclass
class AgreementDetector:
    """Wrap a grid detector (``call(ctx, run) -> LLMCall``) as a ``DetectorAdapter``."""

    inner: GridDetector
    k: int = 3

    @property
    def name(self) -> str:
        return self.inner.name

    def calls(self, ctx: Context) -> list[LLMCall]:
        calls = [self.inner.call(ctx, run) for run in range(1, self.k + 1)]
        for run, call in enumerate(calls, start=1):
            if call.finding is None:
                detail = call.error or (call.raw or "")[:200] or "no reply"
                logger.warning("Detector %s run %d/%d gave no answer (%s): %s",
                               self.inner.model_id, run, self.k, call.status, detail)
        return calls

    def run(self, ctx: Context, run: int = 1) -> Finding:
        return combine(self.calls(ctx), self.k)


def combine(calls: list[LLMCall], k: int) -> Finding:
    """Majority verdict and agreement confidence from k calls (see module docstring)."""
    answers = [c.finding for c in calls if c.finding is not None]
    tin = sum(c.input_tokens or 0 for c in calls)
    tout = sum(c.output_tokens or 0 for c in calls)
    if not answers:
        return Finding(verdict=False, cwe=None, line=None, confidence=0.0,
                       input_tokens=tin, output_tokens=tout)
    votes = Counter(a["verdict"] for a in answers)
    verdict = votes[True] >= votes[False]
    agree = [a for a in answers if a["verdict"] == verdict]
    return Finding(
        verdict=verdict,
        cwe=_mode([a["cwe"] for a in agree]),
        line=_mode([a["line"] for a in agree]),
        confidence=round(len(agree) / k, 4),
        input_tokens=tin,
        output_tokens=tout,
    )


def _mode(values: list[T | None]) -> T | None:
    present = [v for v in values if v is not None]
    if not present:
        return None
    counts = Counter(present)
    best = max(counts.values())
    return next(v for v in present if counts[v] == best)
