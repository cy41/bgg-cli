"""离线打包并全局安装到临时 npm 前缀，只在隔离的 HOME 验证两个可选组件。"""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from zipfile import ZipFile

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

    def test_source_archive_has_bilingual_docs_and_license(self):
        target = self.root / "source.zip"
        self.invoke(sys.executable, "-B", _ROOT / "scripts/package.py", target)
        with ZipFile(target) as archive:
            for name in bundle.PUBLIC_DOCS:
                self.assertEqual(archive.read("bgg-cli/" + name), (_ROOT / name).read_bytes())

    def check_docs(self, tar, version):
        def read(name):
            return tar.extractfile("package/" + name).read().decode("utf-8")

        package = f"{_NAME}@{version}"
        banner = "docs/images/banner.svg"
        docs = {banner, "docs/images/badges.svg", "README.md", "LICENSE", "CHANGELOG.md"}
        readme = read("README.md")
        self.assertTrue(readme.startswith("![BGG CLI"))
        self.assertEqual(readme.count(f"https://cdn.jsdelivr.net/npm/{package}/{banner}"), 1)
        # npm 可能把另一个 README.* 作为包首页。包内只允许根目录的英文入口。
        roots = [p for p in tar.getnames() if re.match(r"^package/readme(?:\.|$)", p, re.I)]
        self.assertEqual(roots, ["package/README.md"])
        self.assertIn("BoardGameGeek in your terminal", readme.splitlines()[0])
        self.assertIn(f"https://cdn.jsdelivr.net/npm/{package}/docs/images/badges.svg", readme)
        self.assertNotIn("img.shields.io", readme)
        for badge in (f"npm v{version}", "macOS", "Chrome 116+", "MIT"):
            self.assertIn(badge, read("docs/images/badges.svg"))
        self.assertLess(readme.index("## Quick start"), readme.index("# 简体中文"))
        self.assertIn("[简体中文](#简体中文)", readme)
        self.assertIn("[English](#quick-start)", readme)
        self.assertIn("## 快速开始", readme)
        self.assertEqual(readme.count("npm install -g " + _NAME), 2)
        for command in (
            "bgg setup skill claude gemini",
            "bgg setup skill --list",
            "bgg language zh",
            "bgg language en",
            "bgg language reset",
            "bgg --locale zh rules 182874 --lang en",
        ):
            for section in readme.split("# 简体中文", 1):
                self.assertIn(command, section)
        self.assertEqual(read("LICENSE"), (_ROOT / "LICENSE").read_text())
        self.assertTrue(read("LICENSE").startswith("MIT License"))
        self.assertIn(f"## {version}\n", read("CHANGELOG.md"))
        for name in ("LICENSE", "CHANGELOG.md"):
            self.assertIn(f"](https://unpkg.com/{package}/{name})", readme)
        for lang in ("zh-CN", "en"):
            image = f"docs/images/auth.{lang}.svg"
            reference = f"docs/reference.{lang}.md"
            docs.update((image, reference))
            self.assertIn(f"](https://cdn.jsdelivr.net/npm/{package}/{image})", readme)
            self.assertIn(f"](https://unpkg.com/{package}/{reference})", readme)
        self.assertEqual(set(bundle.PUBLIC_DOCS), docs | {"README.zh-CN.md"})
        for name in docs:
            if name.endswith(".md"):
                for link in re.findall(r"\]\(([^)]+)\)", read(name)):
                    self.assertTrue(link.startswith(("https://", "#")), (name, link))
            else:
                self.assertEqual(read(name), (_ROOT / name).read_text())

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
            "bggcli/local-notes.txt",
            "bggcli/dev.py",
            "bggcli/local.js",
            "bggcli/private.swift",
            "docs/images/local.svg",
            "docs/reference.local.md",
            "skills/bgg-research/assets/chrome/Cookies",
            "skills/bgg-research/scripts/output/bin/public",
            "skills/bgg-research/scripts/debug.log",
        ):
            path = project / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("never-include-local-fixture", encoding="utf-8")
        flags = ("--ignore-scripts", "--offline")
        (packed,) = json.loads(self.invoke("npm", "run", "--silent", "pack:public", cwd=project))
        self.assertEqual(packed["name"], _NAME)
        archive = project / "output/release" / packed["filename"]
        with tarfile.open(archive) as tar:
            manifest = json.load(tar.extractfile("package/package.json"))
            self.assertEqual(manifest["license"], "MIT")
            self.assertEqual(manifest["version"], packed["version"])
            self.assertFalse(manifest.get("private"))
            self.assertNotIn("repository", manifest)
            self.assertNotIn("scripts", manifest)
            self.assertEqual(
                manifest["publishConfig"],
                {"access": "public", "registry": "https://registry.npmjs.org/"},
            )
            self.check_docs(tar, packed["version"])
            self.assertNotIn("package/CHECKS.md", tar.getnames())
            for member in tar:
                path = Path(member.name)
                self.assertEqual(path.parts[0], "package")
                self.assertNotIn("..", path.parts)
                self.assertTrue(member.isfile(), member.name)
                data = tar.extractfile(member).read()
                for forbidden in (b"never-include-local-fixture", b"github.com/cy41/", b"git+https://"):
                    self.assertNotIn(forbidden, data, member.name)
                self.assertTrue(set(path.parts).isdisjoint({"output", "__pycache__", "games"}))
                self.assertNotIn(path.name, {".env", "Cookies", "profile.json", "local-notes.txt"})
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
        self.assertIn("English", self.invoke(cli, "language"))
        self.assertIn("简体中文", self.invoke(cli, "language", "zh"))
        self.assertIn("查桌游", self.invoke(cli, "--help"))
        self.assertIn("English", self.invoke(cli, "--locale", "en", "language"))
        self.assertIn("English", self.invoke(cli, "language", "reset"))
        self.assertEqual(json.loads(self.invoke(cli, "list", "182874", "--json")), {"items": []})
        self.assertFalse(manifest.exists())
        self.assertFalse(skill.exists())

        hosts = json.loads(self.invoke(cli, "setup", "skill", "claude", "gemini", "--json"))
        for row in hosts["skills"]:
            target = self.home / ("." + row["agent"]) / "skills/bgg-research"
            self.assertEqual(target, Path(row["path"]))
            self.assertEqual(target.resolve(), package / "skills/bgg-research")
            self.assertIn("name: bgg-research", (target / "SKILL.md").read_text())
            self.assertIn(
                packed["version"], self.invoke(sys.executable, target / "scripts/bgg", "--version")
            )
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
