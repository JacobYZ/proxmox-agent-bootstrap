#!/usr/bin/env bash
set -Eeuo pipefail

AGENT_USER="${AGENT_USER:-agentops}"
AGENT_SHELL="${AGENT_SHELL:-/bin/bash}"
AGENT_SUDO_MODE="${AGENT_SUDO_MODE:-preserve}"
INSTALL_TOOLS="${INSTALL_TOOLS:-1}"
OVERWRITE_CONFIG="${OVERWRITE_CONFIG:-0}"
HOST_FACTS_FILE="${HOST_FACTS_FILE:-}"

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd -- "${SCRIPT_DIR}/.." && pwd)"

log() {
  printf '[bootstrap] %s\n' "$*"
}

die() {
  printf '[bootstrap] ERROR: %s\n' "$*" >&2
  exit 1
}

require_root() {
  if [[ "$(id -u)" -ne 0 ]]; then
    die "run as root, or run with sudo"
  fi
}

validate_inputs() {
  if [[ ! "${AGENT_USER}" =~ ^[a-z_][a-z0-9_-]*[$]?$ ]]; then
    die "AGENT_USER must be a valid conservative Linux username"
  fi

  if [[ ! -x "${AGENT_SHELL}" ]]; then
    die "AGENT_SHELL does not exist or is not executable: ${AGENT_SHELL}"
  fi

  case "${AGENT_SUDO_MODE}" in
    preserve | readonly | full) ;;
    *) die "AGENT_SUDO_MODE must be preserve, readonly, or full" ;;
  esac

  if [[ -n "${HOST_FACTS_FILE}" ]]; then
    if [[ "${HOST_FACTS_FILE}" != /* ]]; then
      HOST_FACTS_FILE="${REPO_ROOT}/${HOST_FACTS_FILE}"
    fi
    [[ -f "${HOST_FACTS_FILE}" ]] ||
      die "HOST_FACTS_FILE does not exist: ${HOST_FACTS_FILE}"
  fi
}

install_packages() {
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y \
    sudo \
    polkitd \
    curl \
    ca-certificates \
    git \
    ripgrep \
    jq \
    rsync \
    bubblewrap \
    shellcheck \
    sqlite3 \
    build-essential \
    python3 \
    python3-jsonschema \
    python3-venv \
    unzip \
    gnupg \
    lsb-release
}

create_agent_user() {
  if getent passwd "${AGENT_USER}" >/dev/null; then
    log "user ${AGENT_USER} already exists"
  else
    log "creating user ${AGENT_USER}"
    useradd -m -s "${AGENT_SHELL}" "${AGENT_USER}"
  fi
}

configure_sudo() {
  local sudoers_file="/etc/sudoers.d/90-${AGENT_USER}"

  case "${AGENT_SUDO_MODE}" in
    preserve)
      log "preserving existing sudo policy for ${AGENT_USER}"
      return 0
      ;;
    readonly)
      cat >"${sudoers_file}" <<EOF
# Managed by proxmox-agent-bootstrap (AGENT_SUDO_MODE=readonly)
# Least-privilege read-only Proxmox inspection commands for ${AGENT_USER}.
Cmnd_Alias PROXMOX_AGENT_RO = \\
  /usr/sbin/pvesm status, \\
  /usr/sbin/qm list, \\
  /usr/sbin/qm status [0-9]*, \\
  /usr/sbin/pct list, \\
  /usr/sbin/pct status [0-9]*, \\
  /usr/bin/pvecm status, \\
  /usr/bin/pveversion, \\
  /usr/bin/pveversion -v
${AGENT_USER} ALL=(root) NOPASSWD: PROXMOX_AGENT_RO
EOF
      chmod 0440 "${sudoers_file}"
      visudo -c -f "${sudoers_file}" >/dev/null
      log "read-only Proxmox sudo policy configured at ${sudoers_file}"
      ;;
    full)
      printf '%s ALL=(ALL:ALL) NOPASSWD: ALL\n' "${AGENT_USER}" >"${sudoers_file}"
      chmod 0440 "${sudoers_file}"
      visudo -c -f "${sudoers_file}" >/dev/null
      log "WARNING: full passwordless sudo configured at ${sudoers_file}"
      ;;
  esac
}

copy_if_missing() {
  local src="$1"
  local dst="$2"
  local mode="$3"
  local owner_group="${AGENT_USER}:${AGENT_USER}"
  local agent_home
  local agent_work
  local tmp

  if [[ -e "${dst}" && "${OVERWRITE_CONFIG}" != "1" ]]; then
    log "leaving existing ${dst}"
    return 0
  fi

  agent_home="$(getent passwd "${AGENT_USER}" | cut -d: -f6)"
  agent_work="${agent_home}/work"
  tmp="$(mktemp)"
  sed \
    -e "s|__AGENT_USER__|${AGENT_USER}|g" \
    -e "s|__AGENT_HOME__|${agent_home}|g" \
    -e "s|__AGENT_WORK__|${agent_work}|g" \
    -e "s|__HOSTNAME__|$(hostname)|g" \
    "${src}" >"${tmp}"

  install -D -m "${mode}" -o "${AGENT_USER}" -g "${AGENT_USER}" "${tmp}" "${dst}"
  rm -f "${tmp}"
  chown "${owner_group}" "${dst}"
  log "installed ${dst}"
}

install_host_helpers() {
  install -D -m 0755 \
    "${REPO_ROOT}/scripts/verify-agent-host.sh" \
    "/usr/local/bin/verify-agent-host"
  log "installed /usr/local/bin/verify-agent-host"
}

install_templates() {
  local home_dir
  local codex_agents_source="${REPO_ROOT}/templates/codex-AGENTS.md"
  local rendered_codex_agents=""

  home_dir="$(getent passwd "${AGENT_USER}" | cut -d: -f6)"
  [[ -n "${home_dir}" ]] || die "could not find home for ${AGENT_USER}"

  install -d -m 0700 -o "${AGENT_USER}" -g "${AGENT_USER}" "${home_dir}/.codex"
  install -d -m 0700 -o "${AGENT_USER}" -g "${AGENT_USER}" "${home_dir}/.claude"
  install -d -m 0700 -o "${AGENT_USER}" -g "${AGENT_USER}" "${home_dir}/work"
  install -d -m 0700 -o "${AGENT_USER}" -g "${AGENT_USER}" "${home_dir}/host-facts"

  if [[ -n "${HOST_FACTS_FILE}" ]]; then
    rendered_codex_agents="$(mktemp)"
    {
      cat "${codex_agents_source}"
      printf '\n'
      cat "${HOST_FACTS_FILE}"
    } >"${rendered_codex_agents}"
    codex_agents_source="${rendered_codex_agents}"
  fi

  copy_if_missing "${REPO_ROOT}/templates/codex-config.toml" "${home_dir}/.codex/config.toml" 0600
  copy_if_missing "${codex_agents_source}" "${home_dir}/.codex/AGENTS.md" 0600
  copy_if_missing "${REPO_ROOT}/templates/claude-settings.json" "${home_dir}/.claude/settings.json" 0600

  if [[ -n "${rendered_codex_agents}" ]]; then
    rm -f "${rendered_codex_agents}"
  fi
}

install_user_tools() {
  local node_tools_tmp

  if [[ "${INSTALL_TOOLS}" != "1" ]]; then
    log "skipping user tool install because INSTALL_TOOLS=${INSTALL_TOOLS}"
    return 0
  fi

  log "installing Node, Codex CLI, and Claude Code for ${AGENT_USER}"

  node_tools_tmp="$(mktemp "/tmp/${AGENT_USER}.install-node-tools.XXXXXX")"
  trap 'rm -f "${node_tools_tmp:-}"' RETURN
  install -m 0755 -o "${AGENT_USER}" -g "${AGENT_USER}" \
    "${REPO_ROOT}/install/install-node-tools.sh" "${node_tools_tmp}"

  sudo -iu "${AGENT_USER}" env \
    NVM_VERSION="${NVM_VERSION:-0.40.4}" \
    NODE_VERSION="${NODE_VERSION:-22}" \
    NPM_PACKAGE="${NPM_PACKAGE:-}" \
    CODEX_PACKAGE="${CODEX_PACKAGE:-@openai/codex@latest}" \
    CLAUDE_PACKAGE="${CLAUDE_PACKAGE:-@anthropic-ai/claude-code@latest}" \
    bash "${node_tools_tmp}"

  rm -f "${node_tools_tmp}"
  trap - RETURN
}

print_summary() {
  local home_dir
  home_dir="$(getent passwd "${AGENT_USER}" | cut -d: -f6)"

  cat <<EOF

Bootstrap complete.

User:      ${AGENT_USER}
Home:      ${home_dir}
Workdir:   ${home_dir}/work
Codex:     sudo -iu ${AGENT_USER} bash -lc 'cd ~/work && codex login --device-auth'
Claude:    sudo -iu ${AGENT_USER} bash -lc 'claude'
Verify:    sudo -iu ${AGENT_USER} bash -lc 'node -v; npm -v; codex --version; claude --version; codex doctor; claude doctor'

Review ${home_dir}/.codex/AGENTS.md and confirm its host facts before using the
account for privileged Proxmox work. Start Codex from
${home_dir}/work unless you intentionally need another trusted project.
EOF
}

main() {
  require_root
  validate_inputs

  if command -v pveversion >/dev/null 2>&1; then
    log "detected Proxmox: $(pveversion | sed -n '1p')"
  else
    log "pveversion not found; continuing as Debian-compatible host"
  fi

  install_packages
  create_agent_user
  configure_sudo
  install_host_helpers
  install_templates
  install_user_tools
  print_summary
}

main "$@"
