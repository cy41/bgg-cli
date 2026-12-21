"""离线打包并全局安装到临时 npm 前缀，只在隔离的 HOME 验证两个可选组件。"""

import json
import os
import shutil
import stat
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from scripts import package as bundle

_ROOT = Path(__file__).resolve().parents[1]
_NAME = "@cy41/bgg-cli"
_HOST = "Library/Application Support/Google/Chrome/NativeMessagingHosts/com.bggcli.bridge.json"


@skipUnless(sys.platform == "darwin" and shutil.which("npm"), "需要 macOS 和 npm")
class NpmTests(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.prefix = self.root / "npm prefix"
        self.home = self.root / "test home"
        self.home.mkdir(mode=0o700)
        self.env = {
            "HOME": str(self.home),
            "CODEX_HOME": str(self.home / ".codex"),
            "BGG_HOME": str(self.home / "library"),
            "PATH": os.environ["PATH"],
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
            "npm_config_globalconfig": str(self.root / "npmrc"),
            "npm_config_cache": str(self.root / "npm cache"),
            "npm_config_update_notifier": "false",
        }

    def invoke(self, *args, cwd=None):
        run = subprocess.run(
            args, cwd=cwd or self.home, env=self.env, capture_output=True, text=True, timeout=40
        )
        self.assertEqual(run.returncode, 0, run.stderr or run.stdout)
        return run.stdout

    def test_pack_install_and_setup(self):
        project = self.root / "source"
        ignored = shutil.ignore_patterns(
            ".git",
            ".env*",
            ".npmrc",
            ".venv",
            "node_modules",
            "__pycache__",
            ".ruff_cache",
            "games",
            "output",
            "*.zip",
            "*.tgz",
        )

        def exclude(path, names):
            return ignored(path, names) | {n for n in names if (Path(path) / n).is_symlink()}

        shutil.copytree(_ROOT, project, ignore=exclude)
        # 把异常文件放进正常会发布的子目录，防止通配符过宽。
        for name in (
            ".env",
            "games/182874/rules.pdf",
            "output/run.log",
            "bggcli/__pycache__/cli.pyc",
            "chrome/profile.json",
            "skills/bgg-research/assets/chrome/Cookies",
            "skills/bgg-research/scripts/output/bin/public",
            "skills/bgg-research/scripts/debug.log",
        ):
            path = project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("fixture", encoding="utf-8")
        flags = ("--ignore-scripts", "--offline")
        (packed,) = json.loads(self.invoke("npm", "pack", "--json", *flags, cwd=project))
        self.assertEqual(packed["name"], _NAME)
        archive = project / packed["filename"]
        with tarfile.open(archive) as tar:
            for member in tar:
                path = Path(member.name)
                self.assertEqual(path.parts[0], "package")
                self.assertNotIn("..", path.parts)
                self.assertTrue(member.isfile(), member.name)
                self.assertTrue(set(path.parts).isdisjoint({"output", "__pycache__", "games"}))
                self.assertNotIn(path.name, {".env", "Cookies", "profile.json"})
                self.assertNotIn(path.suffix, {".pyc", ".tgz", ".log", ".pdf", ".zip"})

        self.invoke(
            "npm", "install", "-g", "--prefix", self.prefix, *flags, "--no-audit", "--no-fund", archive
        )
        cli = self.prefix / "bin/bgg"
        package = self.prefix / "lib/node_modules" / _NAME
        manifest = self.home / _HOST
        skill = self.home / ".codex/skills/bgg-research"
        self.assertEqual(cli.resolve(), package / "bgg")
        # 源码安装脚本只供源码用户使用，其余运行文件和完整 Skill 应与独立发行包一致。
        runtime = dict(bundle.sources(bundle.RUNTIME))
        for relative, source in runtime.items():
            if relative != Path("scripts/install.sh"):
                self.assertEqual((package / relative).read_bytes(), source.read_bytes(), str(relative))
        for relative, source in bundle.portable(runtime).items():
            installed = package / bundle.SKILL / relative
            self.assertEqual(installed.read_bytes(), source.read_bytes(), str(installed))
        self.assertIn(packed["version"], self.invoke(cli, "--version"))
        self.assertIn("setup", self.invoke(cli, "--help"))
        self.assertEqual(json.loads(self.invoke(cli, "list", "182874", "--json")), {"items": []})
        self.assertFalse(manifest.exists())
        self.assertFalse(skill.exists())

        setup = json.loads(self.invoke(cli, "setup", "chrome", "--json"))
        self.assertEqual(Path(setup["extension"]), package / "chrome")
        self.assertEqual(Path(setup["manifest"]), manifest)
        extension = json.loads((package / "chrome/manifest.json").read_text())
        self.assertEqual(extension["version"], packed["version"])
        self.assertEqual(set(extension["permissions"]), {"nativeMessaging", "scripting"})
        host = json.loads(manifest.read_text())
        self.assertEqual(stat.S_IMODE(manifest.stat().st_mode), 0o600)
        self.assertEqual(
            host["allowed_origins"], ["chrome-extension://eghchhjhhljllebpjlalobldeoaahbml/"]
        )
        self.assertEqual(Path(host["path"]), package / "scripts/bgg-native")
        self.assertTrue(os.access(host["path"], os.X_OK))
        self.assertFalse(skill.exists())

        setup = json.loads(self.invoke(cli, "setup", "skill", "--json"))
        self.assertEqual(Path(setup["skill"]), skill)
        self.assertTrue(skill.is_symlink())
        self.assertEqual(skill.resolve(), package / "skills/bgg-research")
        self.assertTrue((skill / "SKILL.md").is_file())
        self.assertEqual(host, json.loads(manifest.read_text()))
        self.assertFalse((self.home / ".local/bin/bgg").exists())
