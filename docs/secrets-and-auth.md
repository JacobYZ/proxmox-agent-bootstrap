# Secrets And Auth

This repo should contain only reusable setup material. Agent credentials and
runtime state belong on the target host, outside Git.

## Never Commit

- `~/.codex/auth.json`
- `~/.claude/.credentials.json`
- `~/.codex/history.jsonl`
- `~/.claude/history.jsonl`
- `~/.codex/*.sqlite*`
- `~/.claude/daemon/`
- shell snapshots
- paste caches
- API keys, access tokens, SSH private keys, or browser cookies

## Codex Authentication

Preferred interactive setup:

```bash
sudo -iu agentops bash -lc 'codex login --device-auth'
```

For API-key backed non-interactive work, pass the key through the environment
only for the command that needs it. Avoid storing provider keys in repository
files.

## Claude Code Authentication

Preferred interactive setup:

```bash
sudo -iu agentops bash -lc 'claude'
```

Follow the login prompt and keep the resulting local credentials on that host.

## Headless Exceptions

Copying credential files can be useful for a truly headless host, but it should
be a documented exception:

1. Confirm the destination host is trusted.
2. Copy only over SSH or another encrypted path.
3. Set restrictive file permissions.
4. Remove any temporary copy immediately.
5. Record why the exception was needed.

Example permission repair:

```bash
sudo -iu agentops bash -lc \
  'chmod 600 ~/.codex/auth.json ~/.claude/.credentials.json 2>/dev/null || true'
```
