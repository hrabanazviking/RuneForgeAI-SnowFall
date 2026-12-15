from __future__ import annotations
import signal, sys, threading
from snowfall.config import load_config, ensure_first_run_config
from snowfall.brain.server import BrainServer

def main() -> int:
    ensure_first_run_config()
    cfg = load_config()
    server = BrainServer(cfg).start()
    print(f"snowfall-brain listening on {cfg.host}:{cfg.port} mode={cfg.mode}", flush=True)
    done = threading.Event()
    def _stop(signum, frame):
        done.set()
    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    try:
        while not done.wait(0.2):
            pass
    finally:
        server.stop()
    return 0

if __name__ == "__main__":
    sys.exit(main())
