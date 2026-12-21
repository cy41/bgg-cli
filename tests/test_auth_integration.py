"""运行真实 CLI 和 Native Messaging 主机，只模拟 Chrome 扩展的状态回复。"""

import json
import select
import shutil
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless

from bggcli import native
from scripts import package


@skipUnless(sys.platform == "darwin", "Chrome 本机通信需要 macOS")
class AuthIntegrationTests(TestCase):
    def setUp(self):
        # macOS 的 Unix 套接字路径长度有限，不能直接用 CI 默认的 TMPDIR。
        work = TemporaryDirectory(dir="/tmp", prefix="bgg-auth-")
        self.addCleanup(work.cleanup)
        home = Path(work.name).resolve()
        self.env = {
            "HOME": str(home),
            "BGG_HOME": str(home / "empty library"),
            "PATH": f"{Path(sys.executable).parent}:/usr/bin:/bin",
            "PYTHONNOUSERSITE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        self.manifest = home / (
            "Library/Application Support/Google/Chrome/NativeMessagingHosts/com.bggcli.bridge.json"
        )
        self.root = home / "local installation"
        for name, source in package.sources(package.RUNTIME):
            target = self.root / name
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            target.chmod(package.mode(name))

    def start(self, *argv):
        process = subprocess.Popen(
            argv,
            cwd=self.root,
            env=self.env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        self.addCleanup(self.stop, process)
        return process

    @staticmethod
    def stop(process):
        if process.poll() is None:
            process.kill()
        process.communicate()

    def cli(self, *args):
        return self.start("./bgg", *args, "--json")

    def result(self, process, code=0):
        out, err = process.communicate(timeout=8)
        self.assertEqual(process.returncode, code, (out, err))
        return json.loads(err if code == 1 else out)

    def reply(self, host, session):
        deadline = time.monotonic() + 16
        self.assertEqual(native._receive(host.stdout.fileno(), deadline), {"action": "status"})
        state = {"session": session, "mode": "background", "extension_version": "1.4.0"}
        native._send(host.stdin.fileno(), state, deadline)

    def test_first_login_waits_for_extension_then_sign_in(self):
        self.assertEqual(self.result(self.cli("status"), 6)["session"], "unavailable")
        self.assertFalse(self.manifest.exists())
        login = self.cli("login", "--wait", "15")
        deadline = time.monotonic() + 6
        while not self.manifest.exists() and time.monotonic() < deadline:
            if login.poll() is not None:
                self.fail(f"本机注册前已退出 {login.communicate()}")
            time.sleep(0.03)
        # Chrome 只有读到注册文件后才能启动主机，此时登录命令必须仍在等待。
        self.assertTrue(self.manifest.is_file())
        path = Path(json.loads(self.manifest.read_bytes())["path"])
        self.assertEqual(path, self.root / "scripts/bgg-native")
        host = self.start(path)
        self.reply(host, "guest")
        self.reply(host, "signed_in")
        result = self.result(login)
        self.assertEqual(result["session"], "signed_in")
        self.assertEqual(result["mode"], "background")
        self.assertEqual(result["extension_version"], "1.4.0")
        self.assertEqual(result["via"], "chrome-extension")

        # 已连接的扩展可以继续响应，单独查状态不应补写注册文件。
        self.manifest.unlink()
        status = self.cli("status")
        self.reply(host, "signed_in")
        self.assertEqual(self.result(status)["session"], "signed_in")
        self.assertFalse(self.manifest.exists())
        self.assertEqual(self.result(self.cli("logout"))["session"], "disconnected")
        self.assertEqual(self.result(self.cli("status"))["session"], "disconnected")
        self.assertFalse(self.manifest.exists())

    def test_zero_wait_registers_and_names_the_required_step(self):
        result = self.result(self.cli("login", "--wait", "0"), 6)
        self.assertTrue(self.manifest.is_file())
        self.assertEqual(result["session"], "unavailable")
        self.assertEqual(result["next_action"], "connect_extension")
        self.assertEqual(Path(result["extension"]), self.root / "chrome")

    def test_opt_in_checks_only_status_and_obeys_pause_and_disable(self):
        self.assertEqual(self.result(self.cli("keepalive"))["state"], "off")
        host = self.start(
            sys.executable,
            "-B",
            "-c",
            "from bggcli import keepalive, native; "
            "keepalive.START_DELAY = 0.25; "
            "raise SystemExit(native.serve())",
        )
        sock = Path(self.env["HOME"]) / ".local/share/bgg-cli/bridge.sock"
        deadline = time.monotonic() + 4
        while not sock.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertTrue(sock.exists())
        self.assertFalse(select.select([host.stdout], [], [], 0.35)[0])
        self.assertEqual(self.result(self.cli("keepalive", "on"))["state"], "scheduled")
        self.reply(host, "guest")
        self.reply(host, "guest")
        self.assertEqual(self.result(self.cli("keepalive"))["state"], "paused")
        self.assertFalse(select.select([host.stdout], [], [], 0.65)[0])
        state = self.cli("status")
        self.reply(host, "signed_in")
        self.assertEqual(self.result(state)["session"], "signed_in")
        self.assertEqual(self.result(self.cli("keepalive"))["state"], "active")
        self.assertEqual(self.result(self.cli("keepalive", "off"))["state"], "off")
        self.assertFalse(select.select([host.stdout], [], [], 0.65)[0])
        self.assertIsNone(host.poll())

    def test_login_preserves_foreign_host_registration(self):
        self.manifest.parent.mkdir(parents=True)
        original = b'{"path":"/other/bgg-native"}'
        self.manifest.write_bytes(original)
        self.manifest.chmod(0o600)
        before = self.manifest.stat()
        result = self.result(self.cli("login", "--wait", "0"), 1)
        self.assertTrue(result["error"])
        self.assertEqual(result["next_action"], "check_installation")
        self.assertEqual(self.manifest.read_bytes(), original)
        self.assertEqual(self.manifest.stat().st_ino, before.st_ino)
