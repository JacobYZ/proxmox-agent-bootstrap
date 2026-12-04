# Global Codex Guidance

## Continuity

- Prefer continuity when the user refers to previous Codex work. Check available
  Codex memories, recent rollout summaries, and local session history before
  asking the user to repeat context.
- Treat the resumed conversation as the primary source for active work.
- Honor current user instructions and project guidance over stale recovered
  context.

## Host Context

- This Codex home is on the Proxmox VE host `__HOSTNAME__`, not a guest container
  or VM.
- The local agent user is `__AGENT_USER__`. Verify its current sudo policy
  before relying on elevated access; do not assume unrestricted root access.
- The local agent home is `__AGENT_HOME__`.
- Use `__AGENT_WORK__` as the normal Codex working directory.
- Do not assume this host is in a Proxmox cluster; verify cluster membership
  before any cluster operation.
- Re-check host identity and privilege state before destructive, cross-host, or
  high-impact Proxmox operations:

  ```bash
  hostnamectl
  pveversion -v
  id
  sudo -l
  ```

- Before changing storage, networking, passthrough, VM disks, LXC mounts, or
  firewall rules, show the exact command first and wait for explicit approval.
- Prefer read-only discovery first:

  ```bash
  sudo -n pvesm status
  sudo -n qm list
  sudo -n pct list
  lsblk -f
  df -h
  ```

## Host Facts

- Record this host's role, PBS storage name, VM/CT ID ranges, and any special
  storage or network assumptions below after first boot validation.
- Do not copy assumptions from another Proxmox host without re-checking them on
  this host.

## Secret Handling

- Do not copy or expose `~/.codex/auth.json` or
  `~/.claude/.credentials.json`.
- Re-authenticate on each new host unless there is a deliberate, documented
  headless-auth exception.
