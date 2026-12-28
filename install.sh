#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE_DIR="${SCRIPT_DIR}/.agents/skills/webgl-pro-max"
TARGET_DIR=".claude/skills/webgl-pro-max"
DRY_RUN=0
FORCE=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --force)
      FORCE=1
      shift
      ;;
    --target)
      if [[ $# -lt 2 ]]; then
        echo "Error: --target requires a directory argument" >&2
        exit 2
      fi
      TARGET_DIR="$2"
      shift 2
      ;;
    --target=*)
      TARGET_DIR="${1#*=}"
      shift
      ;;
    -h|--help)
      echo "Usage: ./install.sh [--dry-run] [--force] [--target <dir>]"
      exit 0
      ;;
    *)
      echo "Error: unknown argument '$1'" >&2
      exit 2
      ;;
  esac
done

if [[ ! -d "${SOURCE_DIR}" ]]; then
  echo "Error: skill source directory not found: ${SOURCE_DIR}" >&2
  exit 1
fi

case "${TARGET_DIR}" in
  ""|"/"|"."|".."|"~"|"${HOME:-/nonexistent}"|"${HOME:-/nonexistent}/")
    echo "Error: refusing unsafe --target directory: '${TARGET_DIR}'" >&2
    exit 2
    ;;
esac

if [[ "${DRY_RUN}" -eq 1 ]]; then
  echo "[DRY-RUN] Would copy '${SOURCE_DIR}' -> '${TARGET_DIR}'"
  exit 0
fi

if [[ -e "${TARGET_DIR}" && "${FORCE}" -ne 1 && ! -f "${TARGET_DIR}/SKILL.md" ]]; then
  echo "Error: target '${TARGET_DIR}' already exists and is not a skill directory (pass --force to overwrite)" >&2
  exit 2
fi

mkdir -p "$(dirname "${TARGET_DIR}")"
rm -rf "${TARGET_DIR}"
cp -R "${SOURCE_DIR}" "${TARGET_DIR}"
echo "Installed webgl-pro-max to ${TARGET_DIR}"
