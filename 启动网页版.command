#!/bin/zsh
cd "$(dirname "$0")" || exit 1
exec python3 -B start_web_next.py
