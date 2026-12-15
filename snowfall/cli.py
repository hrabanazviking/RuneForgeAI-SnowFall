"""SnowFall CLI surface (SF-008): serve / run / stop + MCP entry point.
serve: start the brain on demand (plain process, no service).
run:   adopt an existing brain or spawn one (SF-001 rules), report which.
stop:  talk directly to the running brain over its configured socket and
       ask it to stop; an adopted brain is only stopped by explicit stop.
No address is hardcoded: host/port come from config/env only."""
from __future__ import annotations
import argparse, signal, socket, sys, threading
from snowfall.config import load_config, ensure_first_run_config
from snowfall.brain.server import BrainServer
from snowfall.client.launcher import BrainHandle, brain_answers
def _serve() -> int:
    ensure_first_run_config(); cfg = load_config(); server = BrainServer(cfg).start()
    print(f"snowfall-brain listening on {cfg.host}:{cfg.port} mode={cfg.mode}", flush=True)
    done = threading.Event()
    def _stop(s, f): done.set()
    signal.signal(signal.SIGTERM, _stop); signal.signal(signal.SIGINT, _stop)
    server.on_stop = done.set
    try:
        while not done.wait(0.2): pass
    finally: server.stop()
    return 0
def _run() -> int:
    ensure_first_run_config(); cfg = load_config(); handle = BrainHandle(cfg).ensure()
    print(f"snowfall-client connected mode={cfg.mode} {'spawned' if handle.spawned else 'adopted'}", flush=True)
    handle.close(); return 0
def _stop() -> int:
    cfg = load_config()
    if not brain_answers(cfg): print("snowfall: no brain running"); return 0
    try:
        with socket.create_connection((cfg.host, cfg.port), timeout=2) as s:
            s.sendall(b"stop\n"); print(s.recv(1024).decode(errors="replace").strip())
    except OSError as e: print(f"snowfall: stop failed: {e}"); return 1
    return 0
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="snowfall"); sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve"); sub.add_parser("run"); sub.add_parser("stop"); sub.add_parser("mcp")
    args = ap.parse_args(argv)
    if args.cmd == "serve": return _serve()
    if args.cmd == "run": return _run()
    if args.cmd == "stop": return _stop()
    from snowfall.mcp import main as mcp_main; return mcp_main()
if __name__ == "__main__": sys.exit(main())
