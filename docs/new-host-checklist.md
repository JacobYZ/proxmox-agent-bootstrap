# New Host Checklist

Use this checklist when preparing a freshly installed Proxmox host for Codex CLI
and Claude Code.

## 1. Stabilize Proxmox First

Do not install the agent stack until the host itself is sane.

```bash
pveversion -v
hostnamectl
ip -brief addr
df -h
pvesm status
```

Confirm:

- Hostname is correct.
- Static IP and DNS are correct.
- `local` and `local-lvm` match the intended layout.
- The Proxmox Web UI opens.
- PBS storage is configured, or the host can at least reach the PBS network.

Then update and reboot:

```bash
apt update
apt full-upgrade -y
reboot
```

Continue only after the reboot is complete.

## 2. Clone This Repository

```bash
cd /root
apt update
apt install -y git ca-certificates
git clone https://github.com/JacobYZ/proxmox-agent-bootstrap.git
cd proxmox-agent-bootstrap
```

Sanity-check the clone before running scripts:

```bash
git status --short
git log --oneline -5
find . -maxdepth 2 -type f | sort
wc -l README.md install/*.sh docs/*.md templates/*
bash -n install/debian-proxmox-host.sh
bash -n install/install-node-tools.sh
chmod +x install/*.sh
```

The `wc -l` check catches accidental one-line script corruption before
execution.

## 3. Bootstrap With Read-Only Sudo First

Start with least-privilege read-only Proxmox inspection (`AGENT_SUDO_MODE=readonly`):

```bash
AGENT_USER=agentops \
AGENT_SUDO_MODE=readonly \
./install/debian-proxmox-host.sh
```

To pin exact package versions for reproducible rebuilds:

```bash
AGENT_USER=agentops \
AGENT_SUDO_MODE=readonly \
NODE_VERSION=22 \
CODEX_PACKAGE='@openai/codex@latest' \
CLAUDE_PACKAGE='@anthropic-ai/claude-code@latest' \
./install/debian-proxmox-host.sh
```

Only switch to `AGENT_SUDO_MODE=full` if you have made an explicit host-level
trust decision and understand the blast radius.

## 4. Review Configuration

```bash
sudo -iu agentops bash -lc 'sed -n "1,220p" ~/.codex/config.toml'
sudo -iu agentops bash -lc 'sed -n "1,280p" ~/.codex/AGENTS.md'
sudo -iu agentops bash -lc 'sed -n "1,220p" ~/.claude/settings.json'
```

Confirm:

- `~/.codex/config.toml` trusts `~/work`, not the whole home directory.
- `~/.claude/settings.json` keeps dangerous confirmation skips set to `false`.
- `~/.codex/AGENTS.md` names the correct host and does not carry assumptions
  from another Proxmox machine.

Edit host-specific guidance before privileged work:

```bash
sudo -iu agentops nano /home/agentops/.codex/AGENTS.md
```

At minimum, record:

- Host role.
- Whether the host is standalone or clustered.
- PBS remote/storage name.
- Main VM/CT ID range for this host.
- Any storage, networking, GPU, or passthrough assumptions.

## 5. Capture Host Facts

```bash
sudo -iu agentops bash -lc '
mkdir -p ~/host-facts
{
  echo "===== date ====="
  date -Is

  echo "===== identity ====="
  hostnamectl
  id
  sudo -n true && echo "sudo OK"

  echo "===== proxmox ====="
  sudo -n pveversion -v
  sudo -n pvecm status 2>/dev/null || true

  echo "===== storage ====="
  sudo -n pvesm status
  df -h
  lsblk -f
  sudo -n vgs 2>/dev/null || true
  sudo -n lvs -a -o +data_percent,metadata_percent 2>/dev/null || true

  echo "===== vm ct ====="
  sudo -n qm list
  sudo -n pct list

  echo "===== gpu ====="
  sudo -n lspci -Dnn | egrep -i "vga|3d|display|nvidia|intel" || true
  find /dev/dri/by-path -maxdepth 1 -type l -ls 2>/dev/null || true
} | tee ~/host-facts/$(hostname)-$(date +%F).txt
'
```

Use the output to update `~/.codex/AGENTS.md` and, after review, a sanitized
`examples/<hostname>.host.md` file in this repository.

## 6. Verify Tools

```bash
sudo -iu agentops bash -lc '
which node npm codex claude
node -v
npm -v
codex --version
claude --version
codex doctor
claude doctor
'
```

If `claude doctor` reports installation or postinstall problems, see
`docs/troubleshooting.md`.

## 7. Verify Codex UI Support Binaries

```bash
ls -l /usr/bin/pkttyagent
dpkg -S /usr/bin/pkttyagent
/usr/bin/pkttyagent --version
```

`/usr/bin/pkttyagent` is provided by `polkitd`. `pkexec` is not required for
the observed Codex UI error `Failed to execute /usr/bin/pkttyagent`.

## 8. Verify Proxmox Access

```bash
sudo -iu agentops sudo -n true
sudo -iu agentops sudo -n pveversion -v
sudo -iu agentops sudo -n pct list
sudo -iu agentops sudo -n qm list
sudo -iu agentops sudo -n pvesm status
```

If these fail, fix sudo or shell initialization before continuing.

Run the repository verifier with host-specific expectations:

```bash
sudo -iu agentops bash -lc '
EXPECTED_HOSTNAME="$(hostname)" \
REQUIRE_CLUSTER=1 \
REQUIRE_PASSWORDLESS_SUDO=1 \
verify-agent-host
'
```

## 9. Authenticate

```bash
sudo -iu agentops bash -lc 'cd ~/work && codex login --device-auth'
sudo -iu agentops bash -lc 'claude'
```

Do not copy credentials from another host unless you have a specific,
documented headless-auth reason.

## 10. Start Work From The Trusted Directory

```bash
sudo -iu agentops
cd ~/work
codex
```

For the first privileged session on a new host, explicitly remind the agent:

```text
You are on this Proxmox VE host. Before making changes, inspect hostnamectl,
pveversion -v, pvesm status, qm list, and pct list. Do not run destructive
commands without showing the exact command first.
```
