# proxmox-agent-bootstrap

Boring, auditable bootstrap scripts and templates for setting up a dedicated
operator account on a **Proxmox VE** or **Debian** host for local AI coding
agents (**OpenAI Codex CLI** and **Anthropic Claude Code**).

Instead of running agents as `root` with ad-hoc dotfiles, this repo creates an
isolated operator account (`agentops`), installs standard inspection tooling and
Node.js via `nvm`, writes locked-down configuration templates, installs a
post-bootstrap verification script (`verify-agent-host`), and optionally injects
verified host facts into `~/.codex/AGENTS.md`.

## Security Posture First

Privilege escalation on a hypervisor should always be deliberate:

| `AGENT_SUDO_MODE` | Behavior | Recommended for |
| --- | --- | --- |
| `preserve` *(default)* | Leaves existing sudo policy untouched | Hosts with manually managed sudoers |
| `readonly` *(recommended)* | Grants `NOPASSWD` **only** to read-only Proxmox discovery (`pvesm status`, `qm list/status`, `pct list/status`, `pvecm status`, `pveversion`) via `visudo`-checked drop-in | Day-to-day agent diagnostics, drift checks, and plan generation |
| `full` *(opt-in warning)* | Grants passwordless `ALL` sudo | Dedicated, isolated lab hosts only (explicit host-level trust decision) |

Both templates keep destructive guardrails enabled:
- `templates/claude-settings.json` sets `"defaultMode": "default"` and disables dangerous permission-skip prompts.
- `templates/codex-config.toml` trusts only `~/work` (not the entire home directory).
- Credentials (`~/.codex/auth.json`, `~/.claude/.credentials.json`) are never copied or managed by bootstrap scripts.

## Quick Start

Run as `root` (or via `sudo`) on a fresh Proxmox VE or Debian host:

```bash
apt-get update
apt-get install -y git ca-certificates
git clone https://github.com/JacobYZ/proxmox-agent-bootstrap.git
cd proxmox-agent-bootstrap

AGENT_USER=agentops \
AGENT_SUDO_MODE=readonly \
./install/debian-proxmox-host.sh
```

### Inject Verified Host Facts (Optional)

Copy [`examples/pve-node.host.example.md`](examples/pve-node.host.example.md) to
a local private file, replace the placeholders with verified output from your
host, and pass it at bootstrap time:

```bash
AGENT_USER=agentops \
AGENT_SUDO_MODE=readonly \
HOST_FACTS_FILE=/root/pve-node-01.host.md \
./install/debian-proxmox-host.sh
```

### Pin Package Versions for Reproducible Rebuilds

By default, `install/install-node-tools.sh` installs Node 22 LTS and the latest
Codex CLI and Claude Code packages. Pin exact versions via environment variables
when rebuilding an existing host:

```bash
AGENT_USER=agentops \
AGENT_SUDO_MODE=readonly \
NODE_VERSION=22.14.0 \
CODEX_PACKAGE='@openai/codex@latest' \
CLAUDE_PACKAGE='@anthropic-ai/claude-code@latest' \
./install/debian-proxmox-host.sh
```

## Verify the Host

Bootstrap installs `/usr/local/bin/verify-agent-host`. Run it as the operator
user after authenticating:

```bash
sudo -iu agentops bash -lc '
  EXPECTED_HOSTNAME="$(hostname)" \
  REQUIRE_CLUSTER=0 \
  verify-agent-host
'
```

## Included Utilities

- [`install/debian-proxmox-host.sh`](install/debian-proxmox-host.sh): idempotent host bootstrap (apt packages, operator user, sudo policy, templates, Node/agent tools).
- [`install/install-node-tools.sh`](install/install-node-tools.sh): non-root `nvm` + Node + Codex CLI + Claude Code installer.
- [`scripts/verify-agent-host.sh`](scripts/verify-agent-host.sh): read-only verification of user identity, tools, Proxmox CLI access, cluster quorum, and optional LXC health.
- [`scripts/rewrite_codex_session_paths.py`](scripts/rewrite_codex_session_paths.py): safe, backed-up, idempotent Codex session path rewriter when migrating sessions to a new host/workdir.
- [`scripts/merge_codex_rollout_branches.py`](scripts/merge_codex_rollout_branches.py): chronological Codex rollout JSONL branch merger with active-process protection and backups.
- [`docs/new-host-checklist.md`](docs/new-host-checklist.md), [`docs/secrets-and-auth.md`](docs/secrets-and-auth.md), [`docs/troubleshooting.md`](docs/troubleshooting.md).

## Development & Tests

```bash
bash -n install/debian-proxmox-host.sh install/install-node-tools.sh scripts/verify-agent-host.sh
python3 -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)
