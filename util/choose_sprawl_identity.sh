#!/usr/bin/env bash
set -euo pipefail

IDENTITY_KIND="agent"

usage() {
  cat >&2 <<'EOF'
Usage: choose_sprawl_identity.sh [options]

Interactive identity chooser for ~/.cyberspace/identities/.

Behavior:
  - if identities already exist, lets you choose one or create a new one
  - if no identities exist, asks for a first and last name, then creates and registers that name
  - prints the selected config path on stdout

Options:
  --identity-kind KIND     Registration identity kind. Default: agent
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --identity-kind)
      IDENTITY_KIND="${2:-}"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      printf 'Unknown argument: %s\n' "$1" >&2
      usage
      exit 2
      ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

list_identity_configs() {
  local root="$HOME/.cyberspace/identities"
  if [[ ! -d "$root" ]]; then
    return
  fi
  find "$root" -mindepth 2 -maxdepth 2 -type f -name config.toml -print | sort
}

prompt_number() {
  local max="$1"
  local prompt="$2"
  local answer
  while true; do
    printf '%s' "$prompt" >&2
    IFS= read -r answer
    if [[ "$answer" =~ ^[0-9]+$ ]] && (( answer >= 1 && answer <= max )); then
      printf '%s\n' "$answer"
      return
    fi
    printf 'Enter a number between 1 and %s.\n' "$max" >&2
  done
}

choose_existing_or_create() {
  local -n configs_ref=$1
  local count="${#configs_ref[@]}"
  local i=1
  printf 'Existing identities:\n' >&2
  for config_path in "${configs_ref[@]}"; do
    printf '  %d. %s\n' "$i" "$(basename "$(dirname "$config_path")")" >&2
    ((i++))
  done
  printf '  %d. Create new identity\n' "$i" >&2
  local choice
  choice="$(prompt_number "$i" 'Choose an identity: ')"
  if (( choice == i )); then
    printf '__CREATE__\n'
  else
    printf '%s\n' "${configs_ref[$((choice - 1))]}"
  fi
}

create_and_register_new_identity() {
  local first_name=""
  local surname=""

  while [[ -z "$first_name" ]]; do
    printf 'First name: ' >&2
    IFS= read -r first_name
    first_name="$(printf '%s' "$first_name" | xargs)"
  done

  while [[ -z "$surname" ]]; do
    printf 'Last name: ' >&2
    IFS= read -r surname
    surname="$(printf '%s' "$surname" | xargs)"
  done

  local full_name="$first_name $surname"
  local config_path="$HOME/.cyberspace/identities/$full_name/config.toml"

  printf 'Creating and registering: %s\n' "$full_name" >&2
  "$SCRIPT_DIR/create_sprawl_identity_config.sh" --name "$full_name" >&2
  "$SCRIPT_DIR/register_sprawl_identity.sh" --config "$config_path" --name "$full_name" --identity-kind "$IDENTITY_KIND" >&2
  printf 'Human follow-up: back up the new identity immediately before using it further.\n' >&2
  printf '%s\n' "$config_path"
}

main() {
  local -a configs=()
  mapfile -t configs < <(list_identity_configs)

  if ((${#configs[@]} == 0)); then
    create_and_register_new_identity
    return
  fi

  local selected
  selected="$(choose_existing_or_create configs)"
  if [[ "$selected" == "__CREATE__" ]]; then
    create_and_register_new_identity
    return
  fi

  printf '%s\n' "$selected"
}

main "$@"
