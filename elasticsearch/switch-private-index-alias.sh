#!/usr/bin/env bash

set -euo pipefail

readonly ES_URL="${ELASTICSEARCH_URL:-http://localhost:9200}"
readonly ALIAS_NAME="private_notion_chunks_current"
readonly V1_INDEX="private_notion_chunks_v1"
readonly V2_INDEX="private_notion_chunks_v2"
readonly RESPONSE_FILE="$(mktemp)"
trap 'rm -f "${RESPONSE_FILE}"' EXIT

usage() {
  cat <<'EOF'
Usage: ELASTICSEARCH_URL=http://localhost:9200 \
  bash ./elasticsearch/switch-private-index-alias.sh --target v2|v1

Atomically switches private_notion_chunks_current between the fixed v1 and v2
indices. The old physical index is retained for rollback.
EOF
}

target_version=""
case "${1:-}" in
  --target)
    target_version="${2:-}"
    ;;
  --dry-run)
    command -v jq >/dev/null 2>&1 || { echo "jq is required" >&2; exit 1; }
    echo "dry-run ok: supported targets are v1 and v2; alias unchanged"
    exit 0
    ;;
  --help) usage; exit 0 ;;
  *) usage >&2; exit 2 ;;
esac

case "${target_version}" in
  v1) target_index="${V1_INDEX}" ;;
  v2) target_index="${V2_INDEX}" ;;
  *) usage >&2; exit 2 ;;
esac

for command_name in curl jq; do
  command -v "${command_name}" >/dev/null 2>&1 || {
    echo "${command_name} is required" >&2
    exit 1
  }
done

curl_request() {
  if [[ -n "${ELASTICSEARCH_API_KEY:-}" ]]; then
    curl --header "Authorization: ApiKey ${ELASTICSEARCH_API_KEY}" "$@"
  else
    curl "$@"
  fi
}

request() {
  local method="$1"
  local path="$2"
  shift 2
  curl_request --fail-with-body --silent --show-error \
    --request "${method}" "${ES_URL%/}${path}" "$@"
}

get_status() {
  local path="$1"
  curl_request --silent --show-error \
    --output "${RESPONSE_FILE}" \
    --write-out '%{http_code}' \
    "${ES_URL%/}${path}"
}

target_status="$(get_status "/${target_index}")"
if [[ ! "${target_status}" =~ ^2 ]]; then
  echo "target ${target_index} is unavailable (HTTP ${target_status}); refusing to switch" >&2
  exit 1
fi

alias_status="$(get_status "/_alias/${ALIAS_NAME}")"
if [[ ! "${alias_status}" =~ ^2 ]]; then
  echo "alias ${ALIAS_NAME} is unavailable (HTTP ${alias_status}); refusing to switch" >&2
  exit 1
fi

current_indices="$(jq -c 'keys' "${RESPONSE_FILE}")"
jq -e --arg v1 "${V1_INDEX}" --arg v2 "${V2_INDEX}" \
  'length > 0 and all(.[]; . == $v1 or . == $v2)' \
  <<<"${current_indices}" >/dev/null || {
  echo "${ALIAS_NAME} has an unexpected target; refusing to switch" >&2
  exit 1
}

if jq -e --arg target "${target_index}" \
  'length == 1 and .[0] == $target' <<<"${current_indices}" >/dev/null; then
  echo "alias unchanged: ${ALIAS_NAME} -> ${target_index}"
  exit 0
fi

actions="$(jq -cn \
  --arg alias "${ALIAS_NAME}" \
  --arg target "${target_index}" \
  --argjson indices "${current_indices}" \
  '{actions: [($indices[] | {remove: {index: ., alias: $alias}}), {add: {index: $target, alias: $alias}}]}')"
request POST "/_aliases" \
  --header 'Content-Type: application/json' \
  --data "${actions}" >/dev/null

verify_status="$(get_status "/_alias/${ALIAS_NAME}")"
[[ "${verify_status}" =~ ^2 ]] || {
  echo "alias switch completed but verification failed (HTTP ${verify_status})" >&2
  exit 1
}
jq -e --arg target "${target_index}" \
  '(keys | length) == 1 and has($target) and (.[$target].aliases | has("private_notion_chunks_current"))' \
  "${RESPONSE_FILE}" >/dev/null || {
  echo "alias switch verification found an unexpected target" >&2
  exit 1
}

echo "alias switched atomically: ${ALIAS_NAME} -> ${target_index}"
