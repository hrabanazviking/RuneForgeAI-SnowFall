#!/usr/bin/env python3
"""Omission guard: every closed-set action class must appear in the
shipped DEFAULT predicate-requirements table, and every name it requires
must exist in the registry. decide() acts on unlisted classes, so an
omission would be a silent hole (conformance seat's guard, banked)."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from snowfall.protocol.requirements import (ACTION_CLASSES, DEFAULT_PREDICATE_REQUIREMENTS,
                                            PREDICATE_REGISTRY)


def main():
    missing = [c for c in ACTION_CLASSES if c not in DEFAULT_PREDICATE_REQUIREMENTS]
    unknown = [(c, n) for c, names in DEFAULT_PREDICATE_REQUIREMENTS.items()
               for n in names if n not in PREDICATE_REGISTRY]
    if missing or unknown:
        print(f"check_default: FAIL missing={missing} unknown={unknown}"); return 1
    print(f"check_default: OK - all {len(ACTION_CLASSES)} classes present in DEFAULT, "
          f"all required names registered")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
