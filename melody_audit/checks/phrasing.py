"""'Phrases begin too stiffly' (optional polish)."""
from __future__ import annotations

from typing import Any, Dict, List

from ..model import Melody
from .common import PHRASING, PASS, WARN, Result, pct, skipped


def check_phrasing(mel: Melody, cfg: Dict[str, Any]) -> List[Result]:
    c = cfg["phrasing"]
    if not mel.lines:
        return [skipped(PHRASING, "phrase starts", "no sung lines", kind="optional")]
    down = pick = other = 0
    rows: List[str] = []
    for ln in mel.lines:
        n = ln.notes[0]
        off = n.offset_in_bar
        if off == 0:
            down += 1
            kind = "on the downbeat"
        else:
            to_down = n.bar_len - off
            if to_down <= c["pickup_max_beats"]:
                pick += 1
                kind = f"pickup ({float(to_down):g} beat before the downbeat)"
            else:
                other += 1
                kind = f"off-beat entry ({float(off):g} beats into the bar)"
        rows.append(f"line {ln.idx + 1} ({ln.section}): starts {kind}")
    total = len(mel.lines)
    share = down / total
    st = WARN if share >= c["stiff_share_warn"] else PASS
    return [Result(
        PHRASING, "phrases lead in (not always on the downbeat)", st,
        f"{down}/{total} lines ({pct(share)}) start exactly on a bar downbeat; {pick} with a pickup, "
        f"{other} other off-beat entries (warn >= {pct(c['stiff_share_warn'])})",
        {"downbeat_starts": down, "pickups": pick, "other_offbeat": other, "lines": total,
         "downbeat_share": round(share, 3)}, rows, kind="optional")]
