from __future__ import annotations
import argparse, sys, time
from snowfall.config import load_config, ensure_first_run_config
from snowfall.client.launcher import BrainHandle

def main() -> int:
    ap = argparse.ArgumentParser(prog="snowfall-client")
    ap.add_argument("--hold", type=float, default=0.0, help="seconds to stay up after connecting")
    args = ap.parse_args()
    ensure_first_run_config()
    cfg = load_config()
    handle = BrainHandle(cfg).ensure()
    print(f"snowfall-client connected mode={cfg.mode} {'spawned' if handle.spawned else 'adopted'}", flush=True)
    try:
        if args.hold > 0: time.sleep(args.hold)
    finally:
        handle.close()
    return 0

if __name__ == "__main__":
    sys.exit(main())
