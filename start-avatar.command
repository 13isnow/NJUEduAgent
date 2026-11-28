#!/bin/bash
# Existing Dalton conversation and Doubao voice, with Boson audiovisual output.
set -euo pipefail
cd "$(dirname "$0")"
exec ./start-tts.command --chat --avatar "$@"
