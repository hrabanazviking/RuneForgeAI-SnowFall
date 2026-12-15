"""snowfall-client entry point (SF-001 launcher + SF-020 core).

Starts the client core: ensures the on-demand brain (spawn or adopt,
SF-001), spawns the overlay, binds push-to-talk through the portal
when a session bus answers, and starts the portal screencast session.
Where no live Wayland session/portal answers, the client reports the
honest degraded session (SF-003) instead of capturing anything."""
from __future__ import annotations
import argparse, sys, time
from snowfall.config import load_config, ensure_first_run_config
from snowfall.client.core import ClientCore
from snowfall.client.portal import DBusPortalTransport, PortalUnavailable

def main() -> int:
    ap = argparse.ArgumentParser(prog="snowfall-client")
    ap.add_argument("--hold", type=float, default=0.0, help="seconds to stay up after connecting")
    args = ap.parse_args()
    ensure_first_run_config()
    cfg = load_config()
    transport = None
    try:
        transport = DBusPortalTransport(timeout_s=cfg.client_portal_timeout_s)
    except PortalUnavailable as exc:
        print(f"snowfall-client: portal unavailable ({exc.message}); session will be degraded, nothing captured", flush=True)
    mic_source = None
    if cfg.client_mic_command:
        import shlex as _shlex
        from snowfall.client.audio import CommandMicSource
        mic_source = CommandMicSource(_shlex.split(cfg.client_mic_command))
    core = ClientCore(cfg, portal_transport=transport, mic_source=mic_source)
    state = core.start()
    print(f"snowfall-client connected mode={cfg.mode} brain={state['brain']}", flush=True)
    if transport is not None:
        status = core.client.start_capture()
        print(f"snowfall-client capture: {status['status']}" + (f" ({status['reason']})" if status['status'] != 'live' else ''), flush=True)
    try:
        if args.hold > 0:
            deadline = time.monotonic() + args.hold
            while time.monotonic() < deadline:
                if core.client.screencast is not None and core.client.screencast.live:
                    core.client.capture_pw_frame_pump(time.monotonic())
                time.sleep(0.05)
    finally:
        core.quit()
    return 0

if __name__ == "__main__":
    sys.exit(main())
