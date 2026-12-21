import base64
import contextlib
import io
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from scripts import register

_ROOT = Path(__file__).resolve().parents[1]
_ORIGIN = "chrome-extension://bfmcheajhnbjgnhpjgbiefloegniiime/"


class RegisterTests(TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.home = self.root / "home"
        self.home.mkdir(mode=0o700)
        self.project = self.root / "project"
        (self.project / "scripts").mkdir(parents=True)
        extension = self.project / "chrome"
        extension.mkdir()
        self.host = self.project / "scripts/bgg-native"
        shutil.copy2(_ROOT / "scripts/bgg-native", self.host)
        (extension / "manifest.json").write_text(
            json.dumps({"key": base64.b64encode(b"fixture-public-key").decode("ascii")}),
            encoding="utf-8",
        )
        self.folder = self.home / "Library/Application Support/Google/Chrome/NativeMessagingHosts"
        self.destination = self.folder / "com.bggcli.bridge.json"

    def register(self):
        with patch.object(register, "ROOT", self.project), patch.dict(os.environ, HOME=str(self.home)):
            with contextlib.redirect_stdout(io.StringIO()):
                register.register()

    def test_register_creates_private_manifest_for_only_the_extension_and_is_idempotent(self):
        self.register()
        manifest = json.loads(self.destination.read_text("utf-8"))
        self.assertEqual(
            manifest,
            {
                "name": "com.bggcli.bridge",
                "description": "BGG CLI",
                "path": str(self.host),
                "type": "stdio",
                "allowed_origins": [_ORIGIN],
            },
        )
        self.assertEqual(stat.S_IMODE(self.folder.stat().st_mode), 0o700)
        before = self.destination.stat()
        self.assertEqual(stat.S_IMODE(before.st_mode), 0o600)
        self.register()
        self.assertTrue(os.path.samestat(before, self.destination.stat()))

    def test_register_preserves_a_conflicting_manifest_even_if_it_appears_during_install(self):
        real_link = os.link
        other_manifest = b'{"name":"other"}\n'

        def add_other_manifest(staged, destination):
            destination.write_bytes(other_manifest)
            destination.chmod(0o600)
            real_link(staged, destination)

        with patch.object(register.os, "link", side_effect=add_other_manifest):
            with self.assertRaisesRegex(ValueError, "已被占用"):
                self.register()
        self.assertEqual(self.destination.read_bytes(), other_manifest)
        self.assertEqual(list(self.folder.iterdir()), [self.destination])

    def test_register_rejects_manifest_symlink_without_touching_target(self):
        self.folder.mkdir(mode=0o700, parents=True)
        other = self.root / "foreign.json"
        other.write_bytes(b"untouched")
        self.destination.symlink_to(other)
        with self.assertRaisesRegex(ValueError, "已被占用"):
            self.register()
        self.assertTrue(self.destination.is_symlink())
        self.assertEqual(other.read_bytes(), b"untouched")

    def test_register_rejects_even_equal_manifest_with_unsafe_permissions(self):
        self.register()
        before = self.destination.read_bytes()
        self.destination.chmod(0o644)
        with self.assertRaisesRegex(ValueError, "已被占用"):
            self.register()
        self.assertEqual(stat.S_IMODE(self.destination.stat().st_mode), 0o644)
        self.assertEqual(self.destination.read_bytes(), before)

    def test_register_rejects_writable_or_symlinked_directory(self):
        library = self.home / "Library"
        library.mkdir()
        library.chmod(0o777)
        with self.assertRaisesRegex(ValueError, "目录"):
            self.register()
        self.assertEqual(list(library.iterdir()), [])

        library.rmdir()
        outside = self.root / "outside"
        outside.mkdir()
        library.symlink_to(outside, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "目录"):
            self.register()
        self.assertEqual(list(outside.iterdir()), [])

    def test_register_rejects_writable_or_nonexecutable_host(self):
        for mode in (0o777, 0o600):
            with self.subTest(mode=mode):
                self.host.chmod(mode)
                with self.assertRaisesRegex(ValueError, "可执行文件"):
                    self.register()
                self.assertFalse(self.folder.exists())

    def installer(self):
        for name in ("install.sh", "register.py"):
            shutil.copy2(_ROOT / "scripts" / name, self.project / "scripts" / name)
        (self.project / "skills/bgg-research").mkdir(parents=True, exist_ok=True)
        (self.project / "bgg").touch()

        commands = self.root / "simulated-path"
        commands.mkdir(exist_ok=True)
        for name, executable in {
            "dirname": "/usr/bin/dirname",
            "readlink": "/usr/bin/readlink",
            "mkdir": "/bin/mkdir",
            "chmod": "/bin/chmod",
            "python3": sys.executable,
        }.items():
            path = commands / name
            if not path.is_symlink():
                path.symlink_to(executable)
        darwin = commands / "uname"
        darwin.write_text("#!/bin/sh\nprintf 'Darwin\\n'\n", encoding="utf-8")
        darwin.chmod(0o700)
        return subprocess.run(
            [str(self.project / "scripts/install.sh")],
            cwd=self.project,
            env={
                "HOME": str(self.home),
                "PATH": str(commands),
                "CODEX_HOME": str(self.home / "test-codex"),
                "PYTHONDONTWRITEBYTECODE": "1",
            },
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_install_registers_native_host_without_swift_and_is_idempotent(self):
        self.host.chmod(0o600)
        first = self.installer()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(stat.S_IMODE(self.host.stat().st_mode), 0o700)
        self.assertFalse((self.project / "output").exists())
        before = self.destination.stat()
        self.assertEqual(os.readlink(self.home / ".local/bin/bgg"), str(self.project / "bgg"))
        self.assertEqual(
            os.readlink(self.home / "test-codex/skills/bgg-research"),
            str(self.project / "skills/bgg-research"),
        )
        again = self.installer()
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertTrue(os.path.samestat(before, self.destination.stat()))

    def test_install_conflict_stops_before_host_registration(self):
        bgg = self.home / ".local/bin/bgg"
        bgg.parent.mkdir(parents=True)
        bgg.write_bytes(b"existing CLI")
        failed = self.installer()
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("已被占用", failed.stderr)
        self.assertEqual(bgg.read_bytes(), b"existing CLI")
        self.assertFalse(self.destination.exists())
        self.assertFalse((self.home / "test-codex").exists())


class PackageTests(TestCase):
    def package(self, project, target, home):
        return subprocess.run(
            [sys.executable, "-B", str(project / "scripts/package.py"), str(target)],
            env={"HOME": str(home)},
            capture_output=True,
            text=True,
            timeout=10,
        )

    def test_package_includes_chrome_assets_and_executable_host_without_overwriting(self):
        with TemporaryDirectory() as work:
            target = Path(work) / "release.zip"
            result = self.package(_ROOT, target, work)
            self.assertEqual(result.returncode, 0, result.stderr)
            with ZipFile(target) as archive:
                names = set(archive.namelist())
                self.assertNotIn("bgg-cli/chrome/offscreen.html", names)
                self.assertIn("bgg-cli/chrome/manifest.json", names)
                for path in (_ROOT / "chrome").glob("*.js"):
                    self.assertIn(f"bgg-cli/chrome/{path.name}", names)
                self.assertTrue(
                    archive.getinfo("bgg-cli/scripts/bgg-native").external_attr >> 16 & stat.S_IXUSR
                )
                self.assertFalse(any("/output/" in name for name in names))
            before = target.read_bytes()
            self.assertNotEqual(self.package(_ROOT, target, work).returncode, 0)
            self.assertEqual(target.read_bytes(), before)

    def test_package_rejects_symlink_before_creating_archive(self):
        with TemporaryDirectory() as work:
            tmp = Path(work)
            pristine = tmp / "pristine.zip"
            result = self.package(_ROOT, pristine, tmp)
            self.assertEqual(result.returncode, 0, result.stderr)
            with ZipFile(pristine) as archive:
                archive.extractall(tmp)
            project = tmp / "bgg-cli"
            outside = tmp / "outside.js"
            outside.write_text("fixture", encoding="utf-8")
            worker = project / "chrome/worker.js"
            worker.unlink()
            worker.symlink_to(outside)
            target = tmp / "unsafe.zip"
            result = self.package(project, target, tmp)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("chrome/worker.js", result.stderr)
            self.assertFalse(target.exists())
