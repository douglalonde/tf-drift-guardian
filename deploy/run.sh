#!/bin/sh
# Optional wrapper (setup writes launchd jobs that do not need it):  deploy/run.sh scan [--dry-run] | responder
# Secrets come from ~/.drift-guardian/env, which the app reads itself.
cd "$(dirname "$0")/.." || exit 1
PY=.venv/bin/python; [ -x "$PY" ] || PY=python3
case "$1" in
  responder) exec "$PY" -m drift_guardian.responder ;;
  *)         exec "$PY" -m drift_guardian.main "$@" ;;
esac
