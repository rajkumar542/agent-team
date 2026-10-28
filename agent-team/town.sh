#!/usr/bin/env bash
# Linux / macOS / Git Bash launcher. Usage: ./town.sh <command>
export PYTHONPATH="$(cd "$(dirname "$0")" && pwd)${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m town "$@"
