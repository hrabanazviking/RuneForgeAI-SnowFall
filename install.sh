#!/bin/sh
# SnowFall one-command install (SF-044). Per-user, no root, no container,
# no service. The installer prints every system touch it will make and
# asks before making any of them. From-source path: this script.
set -eu
cd "$(dirname "$0")"
python3 -m snowfall.installer --home "$HOME" "$@"
