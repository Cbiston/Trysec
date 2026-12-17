#!/usr/bin/env bash
set -euo pipefail

source_dir=/tmp
destination_root="imports/2026-09-30-tmp"
manifest_path="$destination_root/manifest.json"
readme_path="$destination_root/README.md"
sensitivity_path="$destination_root/sensitivity-report.md"
imported_at="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"

mkdir -p "$destination_root"

is_candidate() {
  local name="$1"
  [[ "$name" =~ ^(b_|c_|d_|p_|platform_|connect_|control_|lifecycle_|idem|dispute|postpay_|dest-) ]] &&
    [[ "$name" != *bash_history* ]]
}

format_for() {
  case "$1" in
    *.json) printf '%s' 'json' ;;
    *.txt) printf '%s' 'text' ;;
    *) printf '%s' 'unknown' ;;
  esac
}

flags_for() {
  local file="$1"
  local -a flags=()
  grep -aEqi 'client_secret|client-secret' "$file" && flags+=(client_secret)
  grep -aEqi 'secret_key|secret-key|private_key|private-key' "$file" && flags+=(secret_key_or_private_key)
  grep -aEqi 'api_key|api-key|access_token|refresh_token' "$file" && flags+=(api_or_access_token)
  grep -aEqi '(^|[^[:alnum:]_])authorization([^[:alnum:]_]|$)' "$file" && flags+=(authorization_header)
  grep -aEqi '(^|[^[:alnum:]_])bearer([^[:alnum:]_]|$)' "$file" && flags+=(bearer_token)
  grep -aEqi 'sk_(test|live)_' "$file" && flags+=(stripe_secret_key)
  grep -aEqi 'rk_(test|live)_' "$file" && flags+=(stripe_restricted_key)
  if ((${#flags[@]} == 0)); then
    printf '%s' '[]'
  else
    printf '%s\n' "${flags[@]}" | jq -Rsc 'split("\n") | map(select(length > 0))'
  fi
}

mapfile -t candidates < <(
  find "$source_dir" -maxdepth 1 -type f ! -name '*bash_history*' -printf '%f\n' |
    while IFS= read -r name; do is_candidate "$name" && printf '%s\n' "$name"; done |
    sort
)

if ((${#candidates[@]} == 0)); then
  printf '%s\n' 'No candidates found; refusing to create an empty import.' >&2
  exit 1
fi

manifest_entries='[]'
sensitivity_lines=()

for name in "${candidates[@]}"; do
  source_path="$source_dir/$name"
  destination_path="$destination_root/$name"
  cp -p -- "$source_path" "$destination_path"

  source_hash="$(sha256sum -- "$source_path" | awk '{print $1}')"
  destination_hash="$(sha256sum -- "$destination_path" | awk '{print $1}')"
  if [[ "$source_hash" != "$destination_hash" ]]; then
    printf 'SHA-256 mismatch for %s; both copies retained.\n' "$name" >&2
    exit 2
  fi

  size="$(stat -c '%s' -- "$source_path")"
  mtime="$(stat -c '%y' -- "$source_path")"
  format="$(format_for "$name")"
  flags="$(flags_for "$destination_path")"
  notes='Preservation copy; contents not altered.'
  if [[ "$flags" != '[]' ]]; then
    sensitivity_lines+=("- \`$name\`: $(jq -r 'join(", ")' <<<"$flags")")
    notes='Potentially sensitive fields detected; preservation copy remains unsanitized.'
  fi

  manifest_entries="$(jq -c \
    --arg filename "$name" \
    --arg source "$source_path" \
    --arg destination "imports/2026-09-30-tmp/$name" \
    --argjson size "$size" \
    --arg mtime "$mtime" \
    --arg sha256 "$source_hash" \
    --arg format "$format" \
    --argjson sensitivity_flags "$flags" \
    --arg import_time "$imported_at" \
    --arg notes "$notes" \
    '. + [{original_filename:$filename, source_path:$source, relative_destination_path:$destination, size:$size, source_mtime:$mtime, sha256:$sha256, import_time:$import_time, detected_format:$format, sensitivity_flags:$sensitivity_flags, notes:$notes}]' \
    <<<"$manifest_entries")"
done

ambiguous_root=()
while IFS= read -r name; do
  [[ -z "$name" ]] && continue
  is_candidate "$name" || ambiguous_root+=("$name")
done < <(find "$source_dir" -maxdepth 1 -type f ! -name '*bash_history*' -printf '%f\n' | sort)

manifest="$(jq -n \
  --arg imported_at "$imported_at" \
  --arg source_directory "$source_dir" \
  --argjson count "${#candidates[@]}" \
  --argjson files "$manifest_entries" \
  '{import_timestamp:$imported_at, source_directory:$source_directory, imported_file_count:$count, files:$files}')"
printf '%s\n' "$manifest" | jq . > "$manifest_path"

{
  printf '# Imported Stripe research artifacts\n\n'
  printf '%s\n' "- Import timestamp: \`$imported_at\`"
  printf '%s\n' '- Source: `/tmp`'
  printf '%s\n' "- Imported regular research files: **${#candidates[@]}**"
  printf '%s\n\n' '- Source files were copied without modification; this directory is potentially sensitive.'
  printf '%s\n' '## Selection'
  printf '%s\n\n' 'Only root-level regular files whose names matched the documented research prefixes were imported. Shell history was excluded.'
  printf '%s\n' '## Ambiguous or unrelated files intentionally not imported'
  if ((${#ambiguous_root[@]} == 0)); then
    printf '%s\n' 'No other root-level regular files were found.'
  else
    for name in "${ambiguous_root[@]}"; do printf '%s\n' "- \`$name\`"; done
  fi
  printf '%s\n' '- Regular files under unrelated temporary/application directories (including `burp*.tmp/`, `tsx-*/`, system-private directories, profiler data, browser data, and locks) were not imported.'
} > "$readme_path"

{
  printf '# Sensitivity report\n\n'
  printf '%s\n\n' 'This report contains filenames and categories only. Values were not printed, validated, redacted, or altered.'
  printf '%s\n' '## Potentially sensitive files'
  if ((${#sensitivity_lines[@]} == 0)); then
    printf '%s\n' 'None detected by the local pattern scan.'
  else
    printf '%s\n' "${sensitivity_lines[@]}"
  fi
  printf '%s\n' '## Scan categories'
  printf '%s\n' '- client secret fields'
  printf '%s\n' '- secret/private key fields'
  printf '%s\n' '- API/access/refresh token fields'
  printf '%s\n' '- Authorization or Bearer headers'
  printf '%s\n' '- Stripe secret or restricted key prefixes'
} > "$sensitivity_path"

printf 'Imported and SHA-256 verified %s regular research files.\n' "${#candidates[@]}"
