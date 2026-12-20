#!/bin/bash
# Double-click to open the Squads DB Editor in your browser.
# If it's already running it just reopens the tab; otherwise it starts the server.
URL="http://127.0.0.1:8799"
if curl -s -o /dev/null --max-time 2 "$URL"; then
  echo "Squads DB Editor already running — opening $URL"
  open "$URL"
else
  echo "Starting Squads DB Editor…  (keep this window open; close it to stop)"
  exec /usr/bin/env python3 "$HOME/Code/fpl-dashboard/tools/squads_editor.py"
fi
