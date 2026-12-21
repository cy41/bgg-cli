"""按需注册 Chrome 本机通信或链接随包分发的 Codex Skill。"""

import json
import os
import runpy
import sys
from pathlib import Path

from .web import EXTENSION

_STANDALONE = EXTENSION.parent.name == "assets" and (EXTENSION.parents[1] / "SKILL.md").is_file()
_ROOT = EXTENSION.parents[1] if _STANDALONE else EXTENSION.parent


def version():
    try:
        value = json.loads((EXTENSION / "manifest.json").read_text("utf-8"))["version"]
        if not isinstance(value, str) or not value:
            raise ValueError
        return value
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError("无法读取随包扩展的版本，请检查安装是否完整。") from None


def chrome():
    script = _ROOT / "scripts/register.py"
    if script.resolve() != script or not script.is_file():
        raise ValueError("缺少可用的本机通信注册脚本。")
    if not all((EXTENSION / name).is_file() for name in ("manifest.json", "worker.js", "filepage.js")):
        raise ValueError("随包 Chrome 扩展不完整。")
    # 按绝对路径加载，避免运行环境里同名 scripts 模块干扰。
    register = runpy.run_path(str(script)).get("register")
    if not callable(register):
        raise ValueError("缺少可用的本机通信注册脚本。")
    manifest = register(restore_executable=True)
    return {"extension": str(EXTENSION), "manifest": str(manifest)}


def skill():
    source = _ROOT if _STANDALONE else _ROOT / "skills/bgg-research"
    required = ("SKILL.md", "scripts/bgg", "scripts/bggcli/cli.py", "assets/chrome/manifest.json")
    if source.resolve() != source or not all((source / name).is_file() for name in required):
        raise ValueError("未找到随包分发的 bgg-research Skill。")
    codex = Path(os.environ.get("CODEX_HOME") or "~/.codex").expanduser().absolute()
    target = codex / "skills/bgg-research"
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        target.symlink_to(source, target_is_directory=True)
    except FileExistsError:
        if not target.is_dir() or not target.samefile(source):
            raise ValueError(f"Skill 路径已被占用，未覆盖 {target}") from None
    return {"skill": str(target)}


def install(component):
    if sys.platform != "darwin":
        raise ValueError("安装 BGG 的 Chrome 扩展或 Codex Skill 需要 macOS。")
    return {"chrome": chrome, "skill": skill}[component]()
