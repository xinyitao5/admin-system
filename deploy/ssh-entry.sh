#!/usr/bin/env bash
set -Eeuo pipefail
export PATH=/usr/bin:/bin
source "$(dirname -- "${BASH_SOURCE[0]}")/common.sh"

command_text=${SSH_ORIGINAL_COMMAND:-}
pattern='^deploy (/[-A-Za-z0-9_./]+) ([0-9a-f]{40}) ([0-9a-f]{64}) ([1-9][0-9]{0,11}) (https://[A-Za-z0-9.:-]+/api/health)$'
[[ $command_text =~ $pattern && ${BASH_REMATCH[1]} == "$ROOT" ]] ||
  fail '该 SSH 密钥只允许向此目录发布指定版本'
exec "$SCRIPTS/deploy.sh" "${BASH_REMATCH[@]:2}"
