#!/bin/bash
cd "$(dirname "$0")" || exit 1
.venv/bin/python -m emporio --check
echo
echo "Microphones on this Mac (put the number in MIC_DEVICE in .env to pick one):"
.venv/bin/python -c "import sounddevice as sd; [print('  ', i, d['name']) for i, d in enumerate(sd.query_devices()) if d['max_input_channels'] > 0]"
read -r -p "Press Enter to close." _
