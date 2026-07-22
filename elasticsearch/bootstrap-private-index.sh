#!/usr/bin/env bash

set -euo pipefail

readonly ES_URL="${ELASTICSEARCH_URL:-http://localhost:9200}"
readonly INDEX_NAME="private_notion_chunks_v1"
readonly ALIAS_NAME="private_notion_chunks_current"
readonly SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly MAPPING_FILE="${SCRIPT_DIR}/index-mapping.json"
readonly RESPONSE_FILE="$(mktemp)"
trap 'rm -f "${RESPONSE_FILE}"' EXIT

usage() {
  cat <<'EOF'
Usage: ELASTICSEARCH_URL=http://localhost:9200 bash ./bootstrap-private-index.sh [--dry-run]

Creates the fixed private_notion_chunks_v1 index and private_notion_chunks_current
alias. Existing settings/mappings and alias targets are validated and never
silently replaced.
EOF
}

case "${1:-}" in
  "") ;;
  --help) usage; exit 0 ;;
  --dry-run) ;;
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

if [[ "${1:-}" == "--dry-run" ]]; then
  jq -e '
    .settings.analysis.analyzer.private_notion_zh.tokenizer == "ik_max_word" and
    .settings.analysis.analyzer.private_notion_search.tokenizer == "ik_smart" and
    .mappings.dynamic == "strict" and
    .mappings.properties.owner_id.type == "keyword" and
    .mappings.properties.notion_database_id.type == "keyword" and
    .mappings.properties.notion_page_id.type == "keyword" and
    .mappings.properties.page_id.type == "keyword" and
    .mappings.properties.page_title.analyzer == "private_notion_zh" and
    .mappings.properties.page_title.search_analyzer == "private_notion_search" and
    .mappings.properties.page_url.index == false and
    .mappings.properties.last_edited_time.type == "date" and
    .mappings.properties.content_hash.type == "keyword" and
    .mappings.properties.chunk_index.type == "integer" and
    .mappings.properties.content.analyzer == "private_notion_zh" and
    .mappings.properties.embedding.dims == 1536 and
    .mappings.properties.embedding.similarity == "cosine"
  ' "${MAPPING_FILE}" >/dev/null
  echo "dry-run ok: ${INDEX_NAME} -> ${ALIAS_NAME} (${MAPPING_FILE})"
  exit 0
fi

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

index_status="$(get_status "/${INDEX_NAME}")"
if [[ "${index_status}" == "404" ]]; then
  request PUT "/${INDEX_NAME}" \
    --header 'Content-Type: application/json' \
    --data-binary "@${MAPPING_FILE}" >/dev/null
elif [[ "${index_status}" =~ ^2 ]]; then
  mapping_status="$(get_status "/${INDEX_NAME}/_mapping")"
  [[ "${mapping_status}" =~ ^2 ]] || {
    echo "failed to read existing ${INDEX_NAME} mapping (HTTP ${mapping_status})" >&2
    exit 1
  }
  expected_mapping="$(jq -c '.mappings' "${MAPPING_FILE}")"
  jq -e --arg index "${INDEX_NAME}" --argjson expected "${expected_mapping}" '
    .[$index].mappings
    | .properties.embedding |= del(.index_options)
    | . == $expected
  ' "${RESPONSE_FILE}" >/dev/null || {
    echo "existing index mapping does not match ${MAPPING_FILE}; refusing to continue" >&2
    exit 1
  }
  settings_status="$(get_status "/${INDEX_NAME}/_settings?flat_settings=true")"
  [[ "${settings_status}" =~ ^2 ]] && jq -e --arg index "${INDEX_NAME}" '
    .[$index].settings["index.number_of_shards"] == "1" and
    .[$index].settings["index.number_of_replicas"] == "0" and
    .[$index].settings["index.analysis.analyzer.private_notion_zh.tokenizer"] == "ik_max_word" and
    .[$index].settings["index.analysis.analyzer.private_notion_search.tokenizer"] == "ik_smart"
  ' "${RESPONSE_FILE}" >/dev/null || {
    echo "existing index settings do not match ${MAPPING_FILE}; refusing to continue" >&2
    exit 1
  }
else
  echo "failed to read ${INDEX_NAME} (HTTP ${index_status}); refusing to continue" >&2
  exit 1
fi

alias_status="$(get_status "/_alias/${ALIAS_NAME}")"
if [[ "${alias_status}" == "404" ]]; then
  request POST "/_aliases" \
    --header 'Content-Type: application/json' \
    --data "$(jq -cn --arg index "${INDEX_NAME}" --arg alias "${ALIAS_NAME}" '{actions:[{add:{index:$index,alias:$alias}}]}')" >/dev/null
elif [[ "${alias_status}" =~ ^2 ]] && jq -e --arg index "${INDEX_NAME}" --arg alias "${ALIAS_NAME}" '
  (keys | length) == 1 and has($index) and (.[$index].aliases | has($alias))
' "${RESPONSE_FILE}" >/dev/null; then
  :
elif [[ ! "${alias_status}" =~ ^2 ]]; then
  echo "failed to read ${ALIAS_NAME} (HTTP ${alias_status}); refusing to continue" >&2
  exit 1
else
  echo "${ALIAS_NAME} exists but does not point only to ${INDEX_NAME}; refusing to continue" >&2
  exit 1
fi

echo "bootstrap ok: ${INDEX_NAME} -> ${ALIAS_NAME}"
