#!/bin/bash
# Opens Emporio's settings (.env) in TextEdit. Finder hides files that start with a dot.
cd "$(dirname "$0")" || exit 1
[ -f .env ] || cp .env.example .env
open -e .env
