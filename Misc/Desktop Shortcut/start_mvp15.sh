#!/bin/bash

APP_DIR="/home/CUBE-X/CubexLatest/v1.8.4/CubexApp_MVP_v1.8.4t"
PYTHON="$APP_DIR/venv/bin/python"
APP="$APP_DIR/app.py"

cd "$APP_DIR" || exit 1

exec "$PYTHON" "$APP" "1.5"
