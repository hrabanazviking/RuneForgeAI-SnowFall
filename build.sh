#!/bin/sh
# One-command build for SnowFall (SF-001): byte-compile every component.
set -eu
cd "$(dirname "$0")"
python3 -m compileall -q snowfall tests
echo "snowfall build ok"
