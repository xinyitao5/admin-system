#!/usr/bin/env bash
set -Eeuo pipefail
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"
[[ $# == 1 ]] || fail '需要指定 inspect、backup 或 migrate'
exec "$DEPLOY_PYTHON" "$SCRIPTS/database.py" "$1" "$ROOT" "$DATABASE_PATH" "$BACKUP_DIR"
