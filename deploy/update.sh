#!/bin/bash
# Runs on the homelab every few minutes. Installs the newest commit that passed CI (branch "live").
# If the new version does not become healthy, the previous one is started again.
set -euo pipefail

start() { docker compose up -d --remove-orphans --wait --wait-timeout 180; }

main() {
  cd "$(dirname "$0")/.."
  git fetch --quiet origin live
  local current target failed
  current=$(git rev-parse HEAD)
  target=$(git rev-parse FETCH_HEAD)
  failed=$(cat .git/failed-commit 2>/dev/null || true)
  if [ "$target" = "$current" ] || [ "$target" = "$failed" ]; then exit 0; fi

  echo "updating ${current:0:7} -> ${target:0:7}"
  git checkout --quiet --detach "$target"
  if ! { docker compose build && docker compose pull --ignore-buildable; }; then
    echo "could not build or download ${target:0:7}, trying again on the next run"
    git checkout --quiet --detach "$current"
    exit 1
  fi
  if start; then
    docker image prune --force >/dev/null
    echo "running ${target:0:7}"
  else
    echo "${target:0:7} is not healthy, going back to ${current:0:7}"
    echo "$target" > .git/failed-commit
    git checkout --quiet --detach "$current"
    docker compose build && start
    exit 1
  fi
}

# Bash reads scripts while running them and git replaces this file, so everything lives in a function.
main; exit
