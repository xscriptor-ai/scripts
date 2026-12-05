#!/usr/bin/env bash
# check-permissions.sh - Audit agent permissions for security risks.
#
# Policy baseline:
#   - safe work is allowed:   edit: allow, bash: {"*": allow, ...}
#   - deletion/destructive:   explicit "<pattern>": ask rules
#   - workspace confinement:  external_directory: {"*": ask}
#   - intentional locks:      bash: deny / "*": deny (read-only auditors)
#
# Usage: ./audit/check-permissions.sh [--agents PATH] [--risk-only]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"

resolve_agents_dir() {
  if [[ -n "${XSCRIPTOR_AGENTS_DIR:-}" ]]; then
    if [[ -d "${XSCRIPTOR_AGENTS_DIR}/agents/agents" ]]; then echo "${XSCRIPTOR_AGENTS_DIR}/agents/agents"
    elif [[ -d "${XSCRIPTOR_AGENTS_DIR}/languages" ]]; then echo "${XSCRIPTOR_AGENTS_DIR}"
    else echo "${XSCRIPTOR_AGENTS_DIR}/agents"; fi
  elif [[ -d "${REPO_ROOT}/../agents/agents" ]]; then echo "$(cd "${REPO_ROOT}/../agents/agents" && pwd)"
  elif [[ -d "${REPO_ROOT}/../agents/languages" ]]; then echo "$(cd "${REPO_ROOT}/../agents" && pwd)"
  else echo "${REPO_ROOT}/../agents/agents"; fi
}
AGENTS_DIR="$(resolve_agents_dir)"
RISK_ONLY=false

while [[ $# -gt 0 ]]; do
  case "$1" in
    --agents) AGENTS_DIR="$2"; shift 2 ;;
    --risk-only) RISK_ONLY=true; shift ;;
    *) echo "Unknown: $1"; exit 1 ;;
  esac
done

UNRESTRICTED=0
UNCONFINED=0
MISSING_DESC=0
MISSING_COLOR=0

while IFS= read -r -d '' file; do
  NAME=${file##*/}
  content=$(<"$file")

  # Read-only agents (bash deny) are intentionally locked: no prompts, no risk.
  if [[ $content =~ (^|$'\n')[[:space:]]+bash:[[:space:]]*deny ]] \
     || [[ $content =~ \"\*\":[[:space:]]*deny ]]; then
    :
  else
    # A broad `allow` with no destructive `ask` rules is the real risk.
    if [[ $content =~ (^|$'\n')[[:space:]]+bash:[[:space:]]*allow ]] \
       || [[ $content =~ \"\*\":[[:space:]]*allow ]]; then
      if [[ ! $content =~ :[[:space:]]*ask ]]; then
        UNRESTRICTED=$((UNRESTRICTED + 1))
        echo "  HIGH RISK: $NAME - bash allow with no destructive ask rules"
      fi
    fi
    # Workspace confinement: external access should ask.
    if [[ $content != *external_directory:* ]]; then
      UNCONFINED=$((UNCONFINED + 1))
      $RISK_ONLY || echo "  WARN: $NAME - no external_directory confinement"
    fi
  fi

  if [[ ! $content =~ (^|$'\n')description: ]]; then
    MISSING_DESC=$((MISSING_DESC + 1))
    echo "  MISSING: $NAME - no description"
  fi

  if [[ ! $content =~ (^|$'\n')color: ]]; then
    MISSING_COLOR=$((MISSING_COLOR + 1))
    $RISK_ONLY || echo "  NO COLOR: $NAME - no color set"
  fi
done < <(find "$AGENTS_DIR" -name '*.md' ! -name 'README.md' -print0 2>/dev/null)

echo ""
echo "==> Audit complete"
echo "    Unrestricted bash (no ask rules): $UNRESTRICTED"
echo "    Missing workspace confinement:    $UNCONFINED"
echo "    Missing description:              $MISSING_DESC"
echo "    No color:                         $MISSING_COLOR"

if [[ $UNRESTRICTED -gt 0 ]]; then
  echo ""
  echo "Note: run ./audit/normalize-permissions.py to add destructive ask rules."
fi
