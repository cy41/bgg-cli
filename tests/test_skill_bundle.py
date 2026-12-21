"""离线验收可单独分发的 bgg-research，子进程只使用临时 HOME。"""

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from zipfile import ZipFile

_ROOT = Path(__file__).resolve().parents[1]
_ORIGIN = "chrome-extension://eghchhjhhljllebpjlalobldeoaahbml/"


class SkillBundleTests(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.home = self.root / "temporary home"
        self.home.mkdir(mode=0o700)
        self.skills = self.home / ".codex/skills"
        self.skill = self.skills / "bgg-research"
        # 即使开发机装着 Swift，纯离线验收也只运行安装及读取本地资料所需的命令。
        tools = self.root / "tools"
        tools.mkdir()
        for name in ("dirname", "readlink", "mkdir", "chmod", "ln"):
            (tools / name).symlink_to(shutil.which(name))
        (tools / "python3").symlink_to(sys.executable)
        uname = tools / "uname"
        uname.write_text("#!/bin/sh\nprintf 'Darwin\\n'\n", encoding="utf-8")
        uname.chmod(0o700)
        self.env = {
            "HOME": str(self.home),
            "PATH": str(tools),
            "CODEX_HOME": str(self.home / ".codex"),
            "BGG_HOME": str(self.home / "library"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
        }

    def invoke(self, *args):
        result = subprocess.run(
            args, cwd=self.home, env=self.env, capture_output=True, text=True, timeout=20
        )
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        return result.stdout

    def package(self, name, *flags, project=_ROOT):
        target = self.root / name
        self.invoke(sys.executable, "-B", project / "scripts/package.py", target, *flags)
        return target

    def test_standalone_matches_full_package_and_includes_runtime_and_extension(self):
        standalone = self.package("skill.zip", "--skill")
        complete = self.package("full.zip")
        with ZipFile(standalone) as skill, ZipFile(complete) as full:
            names = skill.namelist()
            self.assertTrue("bgg-research/SKILL.md" in names, "--skill 缺少独立的 Skill 根目录")
            self.assertEqual(len(names), len(set(names)))
            self.assertEqual(skill.read("bgg-research/LICENSE"), full.read("bgg-cli/LICENSE"))
            self.assertEqual(
                set(names),
                {
                    p.removeprefix("bgg-cli/skills/")
                    for p in full.namelist()
                    if p.startswith("bgg-cli/skills/bgg-research/")
                },
            )
            for name in names:
                item = skill.getinfo(name)
                self.assertTrue(name.startswith("bgg-research/"), name)
                self.assertNotIn("..", Path(name).parts)
                self.assertFalse(stat.S_ISLNK(item.external_attr >> 16), name)
                self.assertEqual(skill.read(name), full.read("bgg-cli/skills/" + name), name)
            for name in (
                "agents/openai.yaml",
                "scripts/register.py",
                "scripts/verify_session.py",
                "scripts/verify_rules.py",
            ):
                self.assertIn("bgg-research/" + name, names)
            for name in ("bgg", "bgg-native", "install.sh"):
                member = "bgg-research/scripts/" + name
                for item in (skill.getinfo(member), full.getinfo("bgg-cli/skills/" + member)):
                    self.assertTrue(item.external_attr >> 16 & stat.S_IXUSR, item.filename)
            for source in (_ROOT / "chrome").iterdir():
                if source.suffix in {".js", ".html"} or source.name == "manifest.json":
                    self.assertEqual(
                        skill.read("bgg-research/assets/chrome/" + source.name), source.read_bytes()
                    )
            for source in (_ROOT / "bggcli").iterdir():
                if source.suffix in {".py", ".swift", ".html", ".js"}:
                    self.assertIn("bgg-research/scripts/bggcli/" + source.name, names)

    @skipUnless(sys.platform == "darwin", "macOS Skill")
    def test_unpacked_skill_can_target_other_agents_without_installing_codex_or_chrome(self):
        with ZipFile(self.package("portable.zip", "--skill")) as archive:
            archive.extractall(self.root)
        source = self.root / "bgg-research"
        command = (sys.executable, "-B", source / "scripts/bgg", "setup", "skill", "claude", "gemini")
        result = json.loads(self.invoke(*command, "--json"))
        self.assertEqual([r["agent"] for r in result["skills"]], ["claude", "gemini"])
        for row in result["skills"]:
            self.assertEqual(Path(row["path"]).resolve(), source)
        self.assertFalse(self.skills.exists())
        self.assertFalse((self.home / "Library").exists())

    def test_repack_does_not_include_generated_or_private_files(self):
        with ZipFile(self.package("source.zip")) as full:
            full.extractall(self.root)
        project = self.root / "bgg-cli"
        skill = project / "skills/bgg-research"
        marker = os.urandom(32)
        for path in (
            project / "output/received.pdf",
            project / "chrome/profile.json",
            project / ".env",
            skill / ".env",
            skill / "scripts/bggcli/__pycache__/cli.pyc",
            skill / "scripts/output/bin/public",
            skill / "assets/chrome/Cookies",
            skill / "assets/chrome/profile.json",
        ):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(marker)
        for target, flags in (("source-again.zip", ()), ("portable-again.zip", ("--skill",))):
            with self.subTest(target=target):
                with ZipFile(self.package(target, *flags, project=project)) as archive:
                    for name in archive.namelist():
                        self.assertFalse(marker in archive.read(name), name)

    def test_fresh_skill_is_relocatable_idempotent_and_usable_without_source_tree(self):
        with ZipFile(self.package("portable.zip", "--skill")) as skill:
            # Python 解压会丢失可执行位，安装脚本也要能够处理这种副本。
            skill.extractall(self.skills)
        scripts = self.skill / "scripts"
        manifest = self.home / (
            "Library/Application Support/Google/Chrome/NativeMessagingHosts/com.bggcli.bridge.json"
        )
        cli = self.home / ".local/bin/bgg"
        for _ in range(2):
            self.invoke("/bin/bash", scripts / "install.sh")
            self.assertTrue(cli.is_symlink())
            self.assertEqual(cli.resolve(), scripts / "bgg")
            self.assertTrue(os.access(cli, os.X_OK))
            host = json.loads(manifest.read_text("utf-8"))
            self.assertEqual(host["name"], "com.bggcli.bridge")
            self.assertEqual(host["type"], "stdio")
            self.assertEqual(host["allowed_origins"], [_ORIGIN])
            self.assertEqual(host["path"], str(scripts / "bgg-native"))
            self.assertTrue(os.access(host["path"], os.X_OK))
            self.assertEqual(stat.S_IMODE(manifest.stat().st_mode), 0o600)
        self.assertEqual(json.loads(self.invoke(cli, "list", "182874", "--json")), {"items": []})
        # 从包外启动，验证双附件验收脚本能导入配套模块，且只跑离线命令。
        probe = """
import runpy, sys
from pathlib import Path
scripts = Path(sys.argv[1])
sys.path.insert(0, str(scripts))
runpy.run_path(str(scripts / 'verify_session.py'))
rules = runpy.run_path(str(scripts / 'verify_rules.py'))
assert rules['run']('list', '182874') == {'items': []}
"""
        self.invoke(sys.executable, "-B", "-c", probe, scripts)
