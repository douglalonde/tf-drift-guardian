#!/bin/zsh
# Loads secrets from ~/.drift-guardian/env (never from the repo) then runs the app.
#   deploy/run.sh scan [--dry-run]      scheduled scan
#   deploy/run.sh responder             Slack button listener (long-running)
set -a; [ -f "$HOME/.drift-guardian/env" ] && . "$HOME/.drift-guardian/env"; set +a
export PATH=/opt/homebrew/bin:/usr/bin:/bin
export DRIFT_CONFIG="${DRIFT_CONFIG:-$HOME/.drift-guardian/config.json}"
cd "$(dirname "$0")/.." || exit 1
case "$1" in
  responder) exec /usr/bin/python3 -m drift_guardian.responder ;;
  *)         exec /usr/bin/python3 -m drift_guardian.main "$@" ;;
esac
