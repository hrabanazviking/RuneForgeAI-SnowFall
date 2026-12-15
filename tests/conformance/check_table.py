#!/usr/bin/env python3
"""Cell-for-cell check: transitions.json (the frozen canonical graph) vs
snowfall.protocol.core.build_transitions under BOTH pause orders.
Gemini's table and the shipped module must agree before either banks."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from snowfall.protocol.core import State, build_transitions


def main():
    frozen = json.loads((Path(__file__).parent / "transitions.json").read_text(encoding="utf-8"))
    bad = []
    cells = 0
    for order in ("takeover_first", "fault_first"):
        table = build_transitions(order)
        for state in State:
            cells += 1
            shipped = sorted(s.value for s in table[state])
            want = sorted(frozen[order][state.value])
            if shipped != want:
                bad.append(f"{order}/{state.value}: shipped {shipped} != frozen {want}")
    if bad:
        print("check_table: MISMATCH"); [print(" ", b) for b in bad]; return 1
    print(f"check_table: OK - {cells} state rows across both orders agree cell-for-cell")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
