#!/usr/bin/env bash

set -euo pipefail

readonly SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly AGENT_SERVICE_DIR="$(cd -- "${SCRIPT_DIR}/../agent-service" && pwd)"
readonly PYTHON_BIN="${PYTHON_BIN:-python3}"

usage() {
  cat <<'EOF'
Usage: ELASTICSEARCH_URL=http://localhost:9200 NOTION_TOKEN=... \
  bash ./elasticsearch/rebuild-private-index-v2.sh [--reset-target] [--dry-run]

Bootstraps and rebuilds the isolated private_notion_chunks_v2 index. The
production alias is never changed by this command.
EOF
}

case "${1:-}" in
  ""|--reset-target|--dry-run) ;;
  --help) usage; exit 0 ;;
  *) usage >&2; exit 2 ;;
esac

for command_name in bash jq "${PYTHON_BIN}"; do
  command -v "${command_name}" >/dev/null 2>&1 || {
    echo "${command_name} is required" >&2
    exit 1
  }
done

if [[ "${1:-}" == "--dry-run" ]]; then
  bash "${SCRIPT_DIR}/bootstrap-private-index-v2.sh" --dry-run
  echo "dry-run ok: v2 rebuild target isolated; alias unchanged"
  exit 0
fi

bash "${SCRIPT_DIR}/bootstrap-private-index-v2.sh"

if [[ "${1:-}" == "--reset-target" ]]; then
  rebuild_command=("${PYTHON_BIN}" scripts/rebuild_notion_index_v2.py --reset-target)
else
  rebuild_command=("${PYTHON_BIN}" scripts/rebuild_notion_index_v2.py)
fi

cd "${AGENT_SERVICE_DIR}"
PYTHONPATH="${AGENT_SERVICE_DIR}${PYTHONPATH:+:${PYTHONPATH}}" \
  "${rebuild_command[@]}"
