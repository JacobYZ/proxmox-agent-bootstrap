# Security Policy

## Threat Model

Running AI coding agents directly on a hypervisor or Debian infrastructure host
carries real blast-radius risk. This repository enforces explicit privilege
boundaries:

- **Default `AGENT_SUDO_MODE=preserve`** makes no sudoers modifications.
- **Recommended `AGENT_SUDO_MODE=readonly`** grants passwordless sudo strictly
  to read-only Proxmox inspection commands (`pvesm status`, `qm list`,
  `qm status`, `pct list`, `pct status`, `pvecm status`, `pveversion`), verified
  via `visudo -c`.
- **`AGENT_SUDO_MODE=full`** is opt-in only and logs an explicit warning. Do not
  use it unless the host is isolated and you accept full host compromise risk if
  an agent session is misused or prompt-injected.
- Claude Code defaults to `"defaultMode": "default"` with dangerous permission
  skip flags explicitly disabled (`false`).
- Auth tokens (`~/.codex/auth.json`, `~/.claude/.credentials.json`) are never
  managed or copied by bootstrap scripts.

## Reporting a Vulnerability

Please report security issues privately via GitHub Security Advisories on this
repository.
