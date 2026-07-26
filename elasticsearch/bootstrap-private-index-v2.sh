#!/usr/bin/env bash

set -euo pipefail

readonly ES_URL="${ELASTICSEARCH_URL:-http://localhost:9200}"
readonly INDEX_NAME="private_notion_chunks_v2"
readonly SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly MAPPING_FILE="${SCRIPT_DIR}/index-mapping-v2.json"
readonly RESPONSE_FILE="$(mktemp)"
trap 'rm -f "${RESPONSE_FILE}"' EXIT

usage() {
  cat <<'EOF'
Usage: ELASTICSEARCH_URL=http://localhost:9200 bash ./elasticsearch/bootstrap-private-index-v2.sh [--dry-run]

Creates or validates the private_notion_chunks_v2 physical index. It never
creates or changes private_notion_chunks_current.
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

if [[ "${1:-}" == "--dry-run" ]]; then
  jq -e '
    .settings.analysis.analyzer.private_notion_zh.tokenizer == "ik_max_word" and
    .settings.analysis.analyzer.private_notion_search.tokenizer == "ik_smart" and
    .mappings.dynamic == "strict" and
    .mappings.properties.doc_kind.type == "keyword" and
    .mappings.properties.parent_id.type == "keyword" and
    .mappings.properties.heading_path.type == "keyword" and
    .mappings.properties.heading_path_text.fields.keyword.type == "keyword" and
    .mappings.properties.section_title.fields.keyword.type == "keyword" and
    .mappings.properties.search_text.type == "text" and
    .mappings.properties.embedding.dims == 1536 and
    .mappings.properties.embedding.similarity == "cosine"
  ' "${MAPPING_FILE}" >/dev/null
  echo "dry-run ok: ${INDEX_NAME} (${MAPPING_FILE})"
  exit 0
fi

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
else
  echo "failed to read ${INDEX_NAME} (HTTP ${index_status}); refusing to continue" >&2
  exit 1
fi

echo "bootstrap ok: ${INDEX_NAME}; alias unchanged"
