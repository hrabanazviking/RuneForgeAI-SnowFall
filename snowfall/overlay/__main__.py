"""SnowFall overlay process (SF-022; SF-001 stub grown, SF-020 supervision).
Separate process, renders only, takes no input focus. With --hold it
stays alive until terminated by the client that spawned it, publishing
its rendered frame as JSON lines to --frame-file (or stdout) so the
supervisor can prove liveness and read the stop-button/banner state.
No service units are created or used."""
import json, signal, sys, time
from snowfall.overlay import OverlayState

def main() -> int:
    args = sys.argv[1:]
    frame_file = None
    if "--frame-file" in args:
        frame_file = args[args.index("--frame-file") + 1]
    compositor = ""
    if "--compositor" in args:
        compositor = args[args.index("--compositor") + 1]
    state = OverlayState(compositor=compositor)
    stop = {"flag": False}
    def _term(signum, frame): stop["flag"] = True
    signal.signal(signal.SIGTERM, _term); signal.signal(signal.SIGINT, _term)
    if "--hold" in args:
        print("snowfall-overlay: holding (supervised by client)", flush=True)
        while not stop["flag"]:
            frame = state.render_frame()
            line = json.dumps(frame, sort_keys=True)
            if frame_file:
                with open(frame_file, "a", encoding="utf-8") as fh: fh.write(line + "\n")
            else:
                print(line, flush=True)
            time.sleep(0.2)
        print("snowfall-overlay: stopped", flush=True)
        return 0
    print(json.dumps(state.render_frame(), sort_keys=True))
    return 0
if __name__ == "__main__":
    sys.exit(main())
