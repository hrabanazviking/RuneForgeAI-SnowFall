"""SnowFall overlay process (SF-001 stub; SF-020 supervision).
Separate process, renders only, takes no input focus. The full overlay
lands in SF-022; here it must simply BE a supervisable process: with
--hold it stays alive until terminated by the client that spawned it."""
import sys, time
def main() -> int:
    if "--hold" in sys.argv:
        print("snowfall-overlay: holding (supervised by client)", flush=True)
        try:
            while True: time.sleep(0.2)
        except KeyboardInterrupt:
            return 0
    print("snowfall-overlay stub: rendering surface not yet implemented (SF-022)")
    return 0
if __name__ == "__main__":
    sys.exit(main())
