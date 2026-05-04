#!/bin/sh
# Wrapper that clears macOS Gatekeeper quarantine before running the generator.
# macOS periodically re-quarantines venv libraries, causing a ~3 minute stall
# on import. This ensures it's always cleared before running.
xattr -dr com.apple.quarantine venv/ 2>/dev/null || true
venv/bin/python3 create-jigsaw.py "$@"
