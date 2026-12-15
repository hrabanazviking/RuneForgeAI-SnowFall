![RuneForgeAI_SnowFall_Norse_Winter_Legends.png](RuneForgeAI_SnowFall_Norse_Winter_Legends.png)

---

# RuneForgeAI-SnowFall
## SnowFall

Open-source, Linux-only clean-room reimplementation of real-time voice+screen computer-use behaviour: any model, local-first where possible, safety-gated through Hugr Gate, interruptible. See `docs/SPEC.md` and `docs/ROADMAP.md`.

---

![Aurora_Over_the_First_Temple.png](Aurora_Over_the_First_Temple.png)

---

### Build (SF-001)

One command, no container tooling:

    ./build.sh

### Run (on demand, no service)

    python3 -m snowfall.client

The client creates a first-run config (mode `dry-run`) if none exists, spawns the brain as a plain child process when no brain answers, adopts an existing brain without owning its lifetime, and on quit stops only a brain it spawned.

Configuration: TOML file (default `~/.config/snowfall/config.toml`, or `$SNOWFALL_CONFIG`), overridden by `SNOWFALL_*` environment variables (`SNOWFALL_HOST`, `SNOWFALL_PORT`, `SNOWFALL_MODE`, `SNOWFALL_LOG_LOCATION`, provider strings). No network address is hardcoded in code. Example: `config.example.toml`.

### Tests

    python3 -m unittest discover -s tests -v
