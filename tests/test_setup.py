"""在独立的用户目录中测试 npm、源码和独立 Skill 的显式安装。"""

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

_ROOT = Path(__file__).resolve().parents[1]
_VERSION = json.loads((_ROOT / "chrome/manifest.json").read_text())["version"]


@skipUnless(sys.platform == "darwin", "Chrome 本机通信需要 macOS")
class SetupTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve() / "temp home"
        self.home.mkdir(mode=0o700)
        self.package = self.home / "test prefix/lib/node_modules/@cy41/bgg-cli"
        self.skill = self.package / "skills/bgg-research"
        self.host = self.package / "scripts/bgg-native"
        self.manifest = self.home / (
            "Library/Application Support/Google/Chrome/NativeMessagingHosts/com.bggcli.bridge.json"
        )
        self.destination = self.home / ".codex/skills/bgg-research"
        self.env = {
            "HOME": str(self.home),
            "BGG_LOCALE": "zh",
            "PATH": os.environ["PATH"],
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        self.copy_runtime(self.package, self.package / "chrome")
        self.copy_runtime(self.skill / "scripts", self.skill / "assets/chrome", standalone=True)
        shutil.copy(_ROOT / "skills/bgg-research/SKILL.md", self.skill)
        self.bin = self.home / "test prefix/bin/bgg"
        self.bin.parent.mkdir(parents=True)
        self.bin.symlink_to(self.package / "bgg")

    def copy_runtime(self, root, chrome, standalone=False):
        scripts = root if standalone else root / "scripts"
        scripts.mkdir(parents=True)
        for name in ("register.py", "bgg-native"):
            shutil.copy(_ROOT / "scripts" / name, scripts)
        shutil.copy(_ROOT / "bgg", root)
        shutil.copytree(_ROOT / "bggcli", root / "bggcli", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(_ROOT / "chrome", chrome)

    def call(self, *args, code=0, text=False):
        command = [sys.executable, "-B", self.bin, *args]
        if not text:
            command.append("--json")
        result = subprocess.run(
            command, cwd=self.home, env=self.env, capture_output=True, text=True, timeout=15
        )
        self.assertEqual(result.returncode, code, result.stderr or result.stdout)
        out = (result.stderr if code else result.stdout).strip()
        return out if text else json.loads(out)

    def test_version_does_not_set_up_chrome_or_skill(self):
        self.assertEqual(self.call("--version", text=True), f"bgg {_VERSION}")
        self.assertEqual(self.call("--version"), {"version": _VERSION})
        self.assertFalse(self.manifest.exists())
        self.assertFalse(self.destination.exists())

    def test_chrome_is_independent_and_repeatable(self):
        self.host.chmod(0o600)
        extension = self.package / "chrome"
        result = self.call("setup", "chrome")
        self.assertEqual(result["extension"], str(extension))
        self.assertEqual(result["manifest"], str(self.manifest))
        before = self.manifest.stat()
        self.assertEqual(stat.S_IMODE(before.st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.host.stat().st_mode), 0o700)
        self.assertEqual(json.loads(self.manifest.read_text())["path"], str(self.host))
        self.assertIn(str(extension), self.call("setup", "chrome", text=True))
        self.assertTrue(os.path.samestat(before, self.manifest.stat()))
        self.assertFalse(self.destination.exists())
        self.assertFalse((self.home / ".local/bin/bgg").exists())

    def test_missing_assets_fail_before_installation(self):
        (self.package / "chrome/filepage.js").unlink()
        (self.skill / "scripts/bgg").unlink()
        self.call("setup", "chrome", code=1)
        self.call("setup", "skill", code=1)
        self.assertFalse(self.manifest.exists())
        self.assertFalse(self.destination.exists())

    def test_conflicting_registration_is_preserved(self):
        self.manifest.parent.mkdir(parents=True)
        self.manifest.write_text('{"path": "other"}')
        self.manifest.chmod(0o600)
        self.assertIn("已被占用", self.call("setup", "chrome", code=1)["error"])
        self.assertEqual(self.manifest.read_text(), '{"path": "other"}')

    def test_chrome_refuses_links_and_unsafe_permissions_before_chmod(self):
        alternate = self.home / "other"
        self.host.rename(alternate)
        alternate.chmod(0o600)
        self.host.symlink_to(alternate)
        self.call("setup", "chrome", code=1)
        self.host.unlink()
        os.link(alternate, self.host)
        self.call("setup", "chrome", code=1)
        self.assertEqual(stat.S_IMODE(alternate.stat().st_mode), 0o600)
        self.host.unlink()
        alternate.rename(self.host)
        self.host.chmod(0o666)
        self.call("setup", "chrome", code=1)
        self.assertEqual(stat.S_IMODE(self.host.stat().st_mode), 0o666)
        self.assertFalse(self.manifest.exists())

    def test_skill_uses_codex_home_and_preserves_foreign_installations(self):
        self.env["CODEX_HOME"] = str(self.home / "another profile")
        target = self.home / "another profile/skills/bgg-research"
        self.assertEqual(self.call("setup", "skill")["skill"], str(target))
        self.assertEqual(target.resolve(), self.skill)
        self.assertIn(str(target), self.call("setup", "skill", text=True))
        self.assertFalse(self.destination.exists())
        self.assertFalse(self.manifest.exists())
        self.assertFalse((self.home / ".local/bin/bgg").exists())
        target.unlink()
        target.symlink_to("missing")
        self.assertIn("已被占用", self.call("setup", "skill", code=1)["error"])
        self.assertEqual(os.readlink(target), "missing")
        target.unlink()
        target.mkdir()
        self.assertIn("已被占用", self.call("setup", "skill", code=1)["error"])
        self.assertTrue(target.is_dir())

    def test_standalone_skill_already_installed_in_default_directory(self):
        self.destination.parent.mkdir(parents=True)
        self.skill.rename(self.destination)
        self.bin = self.destination / "scripts/bgg"
        self.assertEqual(self.call("--version", text=True), f"bgg {_VERSION}")
        self.assertEqual(self.call("setup", "skill")["skill"], str(self.destination))
        self.assertFalse(self.destination.is_symlink())
        self.assertEqual(
            self.call("setup", "chrome")["extension"], str(self.destination / "assets/chrome")
        )
        self.assertEqual(
            json.loads(self.manifest.read_text())["path"], str(self.destination / "scripts/bgg-native")
        )

    def test_skill_list_only_describes_entries_and_never_writes(self):
        before = set(self.home.rglob("*"))
        results = self.call("setup", "skill", "--list")["skills"]
        self.assertEqual(
            {entry["agent"] for entry in results},
            {"codex", "claude", "gemini", "copilot", "cursor", "opencode", "antigravity"},
        )
        self.assertEqual({entry["status"] for entry in results}, {"missing"})
        for agent in ("gemini", "claude"):
            self.assertIn(agent, self.call("setup", "skill", agent, "--list", text=True))
        self.assertIn("未安装", self.call("setup", "skill", "--list", text=True))
        english = self.call("setup", "skill", "--list", "--locale", "en", text=True)
        self.assertIn("not installed", english)
        self.assertEqual(set(self.home.rglob("*")), before)

    def test_skills_select_multiple_agents_with_custom_paths_and_one_source(self):
        profiles = self.home / "other profiles"
        self.env.update(
            CLAUDE_CONFIG_DIR=str(profiles / "claude"),
            GEMINI_CLI_HOME=str(profiles / "google"),
            COPILOT_HOME=str(profiles / "github"),
            XDG_CONFIG_HOME=str(profiles / "xdg"),
        )
        expected = {
            "claude": "claude",
            "gemini": "google/.gemini",
            "copilot": "github",
            "opencode": "xdg/opencode",
        }
        args = ("setup", "skill", *expected, "gemini")
        rows = self.call(*args)["skills"]
        self.assertEqual([e["agent"] for e in rows], list(expected))
        self.assertEqual(rows, self.call(*args)["skills"])
        for row in rows:
            target = profiles / expected[row["agent"]] / "skills/bgg-research"
            self.assertEqual(Path(row["path"]), target)
            self.assertEqual(row["status"], "installed")
            self.assertEqual(target.resolve(), self.skill)
        self.assertFalse(self.manifest.exists())
        self.assertFalse(self.destination.exists())
        self.assertFalse((self.home / ".gemini").exists())

    def test_all_skills_resolve_and_reuse_opencode_compatibility_path(self):
        args = ("setup", "skill")
        result = self.call(*args, "--all")
        self.assertEqual(self.call(*args, "--list"), result)
        self.assertEqual(self.call(*args, "--all"), result)
        paths = {e["agent"]: Path(e["path"]) for e in result["skills"]}
        self.assertEqual(paths["codex"], self.destination)
        self.assertEqual(paths["gemini"], self.home / ".gemini/skills/bgg-research")
        self.assertEqual(paths["cursor"], self.home / ".cursor/skills/bgg-research")
        self.assertEqual(paths["antigravity"], self.home / ".gemini/config/skills/bgg-research")
        self.assertEqual(paths["copilot"], self.home / ".copilot/skills/bgg-research")
        self.assertEqual(paths["claude"], self.home / ".claude/skills/bgg-research")
        self.assertEqual(paths["opencode"], paths["claude"])
        self.assertFalse((self.home / ".config/opencode/skills/bgg-research").exists())
        self.assertTrue(all(p.resolve() == self.skill for p in paths.values()))
        self.assertFalse(self.manifest.exists())
        self.env["OPENCODE_DISABLE_CLAUDE_CODE_SKILLS"] = "1"
        own = self.call(*args, "opencode")["skills"][0]
        self.assertEqual(Path(own["path"]), self.home / ".config/opencode/skills/bgg-research")

    def test_same_shared_gemini_skill_is_reused_and_foreign_shadow_blocks_install(self):
        shared = self.home / ".agents/skills/bgg-research"
        shared.parent.mkdir(parents=True)
        shared.symlink_to(self.skill)
        args = ("setup", "skill", "gemini")
        self.assertEqual(self.call(*args)["skills"][0]["path"], str(shared))
        self.assertFalse((self.home / ".gemini").exists())
        shared.unlink()
        shared.symlink_to("foreign")
        self.assertEqual(self.call(*args, "--list")["skills"][0]["status"], "conflict")
        self.assertIn(str(shared), self.call(*args, "claude", code=1)["error"])
        self.assertEqual(os.readlink(shared), "foreign")
        self.assertFalse((self.home / ".claude").exists())

    def test_conflict_and_failed_write_leave_other_links_untouched(self):
        args = ("setup", "skill")
        self.assertEqual(self.call(*args), {"skill": str(self.destination)})
        conflict = self.home / ".gemini/skills/bgg-research"
        conflict.mkdir(parents=True)
        (conflict / "SKILL.md").write_text("keep me")
        self.assertIn(str(conflict), self.call(*args, "--all", code=1)["error"])
        self.assertFalse((self.home / ".claude").exists())
        self.assertEqual((conflict / "SKILL.md").read_text(), "keep me")
        (self.home / ".cursor").write_text("occupied parent")
        self.call(*args, "codex", "claude", "cursor", code=1)
        self.assertFalse((self.home / ".claude/skills/bgg-research").is_symlink())
        self.assertEqual(self.destination.resolve(), self.skill)

    def test_skill_invalid_options_do_not_modify_profiles(self):
        for args in (
            ("skill", "claude", "../foo"),
            ("skill", "--all", "claude"),
            ("skill", "--list", "--all"),
            ("chrome", "gemini"),
            ("chrome", "--list"),
        ):
            self.call("setup", *args, code=2, text=True)
        self.assertFalse((self.home / ".claude").exists())
        self.assertFalse(self.manifest.exists())
        self.assertFalse(self.destination.exists())
