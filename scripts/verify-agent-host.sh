#!/usr/bin/env bash
set -Eeuo pipefail

EXPECTED_USER="${EXPECTED_USER:-agentops}"
EXPECTED_HOSTNAME="${EXPECTED_HOSTNAME:-}"
REQUIRE_PROXMOX="${REQUIRE_PROXMOX:-1}"
REQUIRE_CLUSTER="${REQUIRE_CLUSTER:-0}"
REQUIRE_PASSWORDLESS_SUDO="${REQUIRE_PASSWORDLESS_SUDO:-0}"
CHECK_LXC_ID="${CHECK_LXC_ID:-}"

fail() {
  printf '[verify] ERROR: %s\n' "$*" >&2
  exit 1
}

log() {
  printf '[verify] %s\n' "$*"
}

require_command() {
  command -v "$1" >/dev/null 2>&1 || fail "required command not found: $1"
}

verify_identity() {
  local actual_user
  local actual_hostname

  actual_user="$(id -un)"
  actual_hostname="$(hostname)"
  [[ "${actual_user}" == "${EXPECTED_USER}" ]] ||
    fail "expected user ${EXPECTED_USER}, got ${actual_user}"

  if [[ -n "${EXPECTED_HOSTNAME}" ]]; then
    [[ "${actual_hostname}" == "${EXPECTED_HOSTNAME}" ]] ||
      fail "expected hostname ${EXPECTED_HOSTNAME}, got ${actual_hostname}"
  fi

  [[ -d "${HOME}/work" ]] || fail "work directory is missing: ${HOME}/work"
  log "identity OK: ${actual_user}@${actual_hostname}"
}

verify_tools() {
  local command_name

  for command_name in git rg jq node npm codex claude; do
    require_command "${command_name}"
  done

  node --version
  npm --version
  codex --version
  claude --version
  log "agent tools OK"
}

verify_proxmox() {
  if [[ "${REQUIRE_PROXMOX}" != "1" ]]; then
    return 0
  fi

  require_command pveversion
  pveversion | sed -n '1p'

  if [[ "${REQUIRE_PASSWORDLESS_SUDO}" == "1" ]]; then
    sudo -n true || fail "passwordless sudo is required but unavailable"
    log "passwordless sudo OK"
  fi

  sudo -n pvesm status >/dev/null
  sudo -n qm list >/dev/null
  sudo -n pct list >/dev/null
  log "Proxmox CLI access OK"
}

verify_cluster() {
  local cluster_status
  local node_count

  if [[ "${REQUIRE_CLUSTER}" != "1" ]]; then
    return 0
  fi

  cluster_status="$(sudo -n pvecm status)"
  grep -q '^Quorate:[[:space:]]*Yes$' <<<"${cluster_status}" ||
    fail "cluster is not quorate"
  node_count="$(awk '/^Nodes:/ { print $2; exit }' <<<"${cluster_status}")"
  [[ "${node_count}" =~ ^[0-9]+$ && "${node_count}" -ge 2 ]] ||
    fail "cluster has fewer than two nodes"
  log "cluster quorum OK"
}

verify_lxc() {
  local status

  if [[ -z "${CHECK_LXC_ID}" ]]; then
    return 0
  fi

  status="$(sudo -n pct status "${CHECK_LXC_ID}")"
  [[ "${status}" == "status: running" ]] ||
    fail "LXC ${CHECK_LXC_ID} is not running"
  log "LXC ${CHECK_LXC_ID} is running"
}

main() {
  verify_identity
  verify_tools
  verify_proxmox
  verify_cluster
  verify_lxc
  log "all checks passed"
}

main "$@"
