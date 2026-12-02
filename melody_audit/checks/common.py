"""Result type and small helpers shared by all checks."""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any, Dict, Iterable, List, Optional, Sequence

PASS, WARN, FAIL, SKIPPED, WAIVED, INFO = "PASS", "WARN", "FAIL", "SKIPPED", "WAIVED", "INFO"

# group names, in report order
RHYTHM, MOTIF, CONTRAST, PHRASING, PRESERVE = "RHYTHM", "MOTIF", "CONTRAST", "PHRASING", "PRESERVE"


@dataclass
class Result:
    group: str
    name: str
    status: str
    summary: str
    metrics: Dict[str, Any] = field(default_factory=dict)
    detail: List[str] = field(default_factory=list)
    # Deprecated in v2: kept for one release so existing JSON consumers still
    # see the old grouping.  ``role`` is authoritative.
    # "weakness"  : one of the four shortcomings (counts toward the flatness score)
    # "optional"  : polish item, can warn but never fail
    # "constraint": must be preserved ("what to preserve")
    kind: str = "weakness"
    # v2 role.  ``score`` counts toward the legacy flatness number, ``guard`` is
    # a hard invariant (compare mode), ``info`` is a diagnostic with a liked
    # reference range and never counts toward a score.
    role: str = "info"

    def to_dict(self) -> Dict[str, Any]:
        return {"group": self.group, "name": self.name, "status": self.status,
                "kind": self.kind, "role": self.role,
                "summary": self.summary, "metrics": self.metrics, "detail": self.detail}


def skipped(group: str, name: str, reason: str, kind: str = "weakness") -> Result:
    return Result(group, name, SKIPPED, reason, kind=kind)


def band_high_bad(value: float, warn_above: float, fail_above: float) -> str:
    """Larger value is worse."""
    if value > fail_above:
        return FAIL
    if value > warn_above:
        return WARN
    return PASS


def band_low_bad(value: float, warn_below: float, fail_below: float) -> str:
    """Smaller value is worse."""
    if value < fail_below:
        return FAIL
    if value < warn_below:
        return WARN
    return PASS


def entropy_bits(values: Iterable[Any]) -> float:
    c = Counter(values)
    n = sum(c.values())
    if n == 0:
        return 0.0
    return -sum((k / n) * math.log2(k / n) for k in c.values())


def median(xs: Sequence[float]) -> float:
    s = sorted(xs)
    n = len(s)
    if n == 0:
        return 0.0
    mid = n // 2
    return float(s[mid]) if n % 2 else (float(s[mid - 1]) + float(s[mid])) / 2.0


def percentile(xs: Sequence[float], q: float) -> float:
    """Linear-interpolated percentile (q in 0..1); 0.0 for an empty sequence."""
    s = sorted(float(x) for x in xs)
    if not s:
        return 0.0
    if len(s) == 1:
        return s[0]
    pos = (len(s) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def pct(x: float) -> str:
    return f"{100 * x:.0f}%"


def edit_distance(a: Sequence[Any], b: Sequence[Any]) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def similarity(a: Sequence[Any], b: Sequence[Any]) -> float:
    """1 - normalised edit distance; two empty sequences count as identical."""
    m = max(len(a), len(b))
    return 1.0 if m == 0 else 1.0 - edit_distance(a, b) / m
