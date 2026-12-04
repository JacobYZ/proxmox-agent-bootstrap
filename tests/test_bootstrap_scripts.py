from __future__ import annotations

import json
import subprocess
import tomllib
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


class BootstrapScriptsTests(unittest.TestCase):
    def test_shell_scripts_have_valid_bash_syntax(self) -> None:
        scripts = [
            REPO_ROOT / "install" / "debian-proxmox-host.sh",
            REPO_ROOT / "install" / "install-node-tools.sh",
            REPO_ROOT / "scripts" / "verify-agent-host.sh",
        ]
        for script in scripts:
            proc = subprocess.run(
                ["bash", "-n", str(script)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"{script.name}: {proc.stderr}")

    def test_templates_parse_and_enforce_safe_defaults(self) -> None:
        claude_cfg = json.loads(
            (REPO_ROOT / "templates" / "claude-settings.json").read_text(encoding="utf-8")
        )
        self.assertEqual(claude_cfg["permissions"]["defaultMode"], "default")
        self.assertFalse(claude_cfg["skipDangerousModePermissionPrompt"])
        self.assertFalse(claude_cfg["skipAutoPermissionPrompt"])

        codex_cfg = tomllib.loads(
            (REPO_ROOT / "templates" / "codex-config.toml").read_text(encoding="utf-8")
        )
        self.assertIn("__AGENT_WORK__", codex_cfg["projects"])
        self.assertNotIn("model", codex_cfg)

    def test_bootstrap_supports_preserve_readonly_and_full_sudo_modes(self) -> None:
        text = (REPO_ROOT / "install" / "debian-proxmox-host.sh").read_text(encoding="utf-8")
        self.assertIn("preserve | readonly | full", text)
        self.assertIn("Cmnd_Alias PROXMOX_AGENT_RO", text)
        self.assertIn("AGENT_SUDO_MODE=\"${AGENT_SUDO_MODE:-preserve}\"", text)


if __name__ == "__main__":
    unittest.main()
