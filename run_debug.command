#!/bin/bash
# Same as run.command but stays in this window with live logs, for troubleshooting.
cd "$(dirname "$0")" || exit 1
.venv/bin/python -m emporio
read -r -p "Press Enter to close." _
