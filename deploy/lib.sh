# shellcheck shell=bash
# Shared by the scripts in this folder. Not run by itself.
set -euo pipefail
deploy=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
env_file=${ENV_FILE:-$deploy/.env}
# When the last good backup finished. The daily check reads it.
# shellcheck disable=SC2034
state_dir=${STATE_DIR:-/var/lib/openings}
export RCLONE_CONFIG=${RCLONE_CONFIG:-/root/.config/rclone/rclone.conf}
export COMPOSE_PROGRESS=${COMPOSE_PROGRESS:-quiet}
cd "$deploy"

say() { printf '%s\n' "$*"; }
stop() {
  printf '%s\n' "$*" >&2
  exit 1
}

# One value from .env. The file is read, not run, because a password can hold characters that
# mean something to the shell.
setting() {
  local value
  value=$(sed -n "s/^$1=//p" "$env_file" | tail -n 1)
  case $value in
    \'*\') value=${value#\'} value=${value%\'} ;;
    \"*\") value=${value#\"} value=${value%\"} ;;
  esac
  printf '%s' "${value:-${2:-}}"
}

dc() { docker compose --env-file "$env_file" "$@"; }

# Runs psql or a similar program as the database's superuser, over the container's own socket.
in_postgres() { dc exec -T --env PGOPTIONS="-c client_min_messages=warning" postgres "$@"; }

# Runs a shell line where the resume folder is /data/resumes. Nothing else is reachable from it.
in_files() { dc --profile tools run --rm -T --no-deps files "$1"; }

need() {
  local tool
  for tool in "$@"; do
    command -v "$tool" >/dev/null || stop "$tool is missing. Install it with: sudo apt install $tool"
  done
}
