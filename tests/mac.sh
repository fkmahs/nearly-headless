#!/bin/bash
set -euo pipefail

if [[ $(uname -s) != Darwin ]]; then
  echo "Run this check on macOS." >&2
  exit 1
fi

cd "$(dirname "$0")/.."
commit=$(git rev-parse HEAD)
status=$(git status --porcelain)
[[ -z "$status" ]] || { echo "Use a clean checkout." >&2; exit 1; }
version=$(sw_vers -productVersion)
HOME=$(mktemp -d)
export HOME
trap 'rm -rf "$HOME"' EXIT
unset NH_SETTINGS
export NH_AUTO_UPDATE=0

bin/nh --version
bin/wk --version
echo 'owner = "CI"' > "$HOME/s.toml"
echo '{"session_id": "ci", "last_assistant_message": "done"}' | bin/nh --settings "$HOME/s.toml" reply-check
echo '{"session_id": "ci"}' | bin/nh --settings "$HOME/s.toml" recall
echo "PASS $commit on macOS $version"
