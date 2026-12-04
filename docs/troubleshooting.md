# Troubleshooting

Known bootstrap warnings and follow-up checks.

## Codex UI Failed To Execute pkttyagent

On a minimal Proxmox VE host, the local Codex UI may show a red message:

```text
Failed to execute /usr/bin/pkttyagent
```

`/usr/bin/pkttyagent` is provided by the Debian package `polkitd`.

Verify:

```bash
ls -l /usr/bin/pkttyagent
dpkg -S /usr/bin/pkttyagent
/usr/bin/pkttyagent --version
```

Fix:

```bash
apt update
apt install -y polkitd
```

`pkexec` is not required for this observed Codex UI error.

## Claude Code npm allow-scripts Warning

The bootstrap explicitly allows the official Claude Code package postinstall.
Older bootstrap revisions or manual installs may print a warning like:

```text
npm warn allow-scripts ... @anthropic-ai/claude-code ... postinstall
```

If `claude --version` and `claude doctor` both pass, do not change anything.

If Claude reports an installation, postinstall, or auto-update problem, allow
the package's install script for the agent user and reinstall the pinned
package:

```bash
sudo -iu agentops bash -lc '
npm config set allow-scripts=@anthropic-ai/claude-code --location=user
npm install -g @anthropic-ai/claude-code@2.1.195 --allow-scripts=@anthropic-ai/claude-code
claude doctor
'
```

The permission is scoped to `@anthropic-ai/claude-code`; do not broadly allow
all npm install scripts.

## Existing Install Uses The Old Home Trust

Older versions of this repo trusted the whole agent home in
`~/.codex/config.toml`. Tighten that to the work directory:

```bash
sudo -iu agentops bash -lc '
mkdir -p ~/work
perl -0pi -e '"'"'s#\[projects\."/home/agentops"\]\ntrust_level = "trusted"#[projects."/home/agentops/work"]\ntrust_level = "trusted"#'"'"' ~/.codex/config.toml
sed -n "1,120p" ~/.codex/config.toml
'
```

Start Codex from `~/work` unless you intentionally need a different trusted
project.

## Existing Claude Settings Skip Confirmation

Older versions of this repo set Claude Code confirmation skips to `true`.
Tighten them on high-privilege Proxmox hosts:

```bash
sudo -iu agentops bash -lc '
jq '"'"'
  .skipDangerousModePermissionPrompt = false |
  .skipAutoPermissionPrompt = false
'"'"' ~/.claude/settings.json > /tmp/claude-settings.json
install -m 0600 -o agentops -g agentops /tmp/claude-settings.json ~/.claude/settings.json
rm /tmp/claude-settings.json
cat ~/.claude/settings.json
'
```
