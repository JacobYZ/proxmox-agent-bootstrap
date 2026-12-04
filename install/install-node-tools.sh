#!/usr/bin/env bash
set -Eeuo pipefail

NVM_VERSION="${NVM_VERSION:-0.40.4}"
NODE_VERSION="${NODE_VERSION:-22}"
NPM_PACKAGE="${NPM_PACKAGE:-}"
CODEX_PACKAGE="${CODEX_PACKAGE:-@openai/codex@latest}"
CLAUDE_PACKAGE="${CLAUDE_PACKAGE:-@anthropic-ai/claude-code@latest}"

log() {
  printf '[node-tools] %s\n' "$*"
}

append_nvm_loader() {
  local target="$1"

  touch "${target}"
  # shellcheck disable=SC2016
  if grep -Fq 'NVM_DIR="$HOME/.nvm"' "${target}"; then
    return 0
  fi

  cat >>"${target}" <<'EOF'

# nvm
export NVM_DIR="$HOME/.nvm"
[ -s "$NVM_DIR/nvm.sh" ] && . "$NVM_DIR/nvm.sh"
[ -s "$NVM_DIR/bash_completion" ] && . "$NVM_DIR/bash_completion"
EOF
}

install_nvm() {
  export NVM_DIR="${HOME}/.nvm"

  if [[ -s "${NVM_DIR}/nvm.sh" ]]; then
    log "nvm already installed"
  else
    log "installing nvm ${NVM_VERSION}"
    curl -fsSL "https://raw.githubusercontent.com/nvm-sh/nvm/v${NVM_VERSION}/install.sh" | bash
  fi

  append_nvm_loader "${HOME}/.bashrc"
  append_nvm_loader "${HOME}/.profile"

  # shellcheck disable=SC1091
  . "${NVM_DIR}/nvm.sh"
}

install_node_and_tools() {
  log "installing Node ${NODE_VERSION}"
  nvm install "${NODE_VERSION}"
  nvm alias default "${NODE_VERSION}"
  nvm use default

  if [[ -n "${NPM_PACKAGE}" ]]; then
    log "installing ${NPM_PACKAGE}"
    npm install -g "${NPM_PACKAGE}"
  fi

  log "installing ${CODEX_PACKAGE}"
  npm install -g "${CODEX_PACKAGE}"

  log "installing ${CLAUDE_PACKAGE}"
  npm install -g "${CLAUDE_PACKAGE}"
}

print_versions() {
  log "installed versions"
  node -v
  npm -v
  codex --version
  claude --version
}

main() {
  if [[ "$(id -u)" -eq 0 ]]; then
    printf '[node-tools] ERROR: do not run install-node-tools.sh as root\n' >&2
    exit 1
  fi

  install_nvm
  install_node_and_tools
  print_versions
}

main "$@"
