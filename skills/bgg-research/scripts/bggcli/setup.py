"""按需注册 Chrome 本机通信或链接随包分发的 Agent Skill。"""

import json
import os
import runpy
import sys
from pathlib import Path

from .i18n import tr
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
        raise ValueError(
            tr(
                "Could not read the bundled extension version. Check that the installation is complete.",
                "无法读取随包扩展的版本，请检查安装是否完整。",
            )
        ) from None


def chrome():
    script = _ROOT / "scripts/register.py"
    bad_script = tr(
        "The native messaging host registration script is missing or invalid.",
        "缺少可用的本机通信注册脚本。",
    )
    if script.resolve() != script or not script.is_file():
        raise ValueError(bad_script)
    if not all((EXTENSION / name).is_file() for name in ("manifest.json", "worker.js", "filepage.js")):
        raise ValueError(tr("The bundled Chrome extension is incomplete.", "随包 Chrome 扩展不完整。"))
    # 按绝对路径加载，避免运行环境里同名 scripts 模块干扰。
    register = runpy.run_path(str(script), init_globals={"tr": tr}).get("register")
    if not callable(register):
        raise ValueError(bad_script)
    manifest = register(restore_executable=True)
    return {"extension": str(EXTENSION), "manifest": str(manifest)}


# 各客户端自己的全局目录。Gemini CLI 的环境变量指向 .gemini 的父目录。
AGENTS = {
    "codex": ("Codex", "CODEX_HOME", "~/.codex", ""),
    "claude": ("Claude Code", "CLAUDE_CONFIG_DIR", "~/.claude", ""),
    "gemini": ("Gemini CLI", "GEMINI_CLI_HOME", "~", ".gemini"),
    "copilot": ("GitHub Copilot", "COPILOT_HOME", "~/.copilot", ""),
    "cursor": ("Cursor", None, "~/.cursor", ""),
    "opencode": ("OpenCode", "XDG_CONFIG_HOME", "~/.config", "opencode"),
    "antigravity": ("Antigravity", None, "~/.gemini/config", ""),
}


def _entry(agent, source):
    _, env, default, suffix = AGENTS[agent]
    base = Path((env and os.environ.get(env)) or default).expanduser().absolute()
    target = base / suffix / "skills/bgg-research"
    paths = [target]
    # 复用已有共享链接，避免 Gemini CLI 对同名 Skill 发出冲突警告。
    if agent in {"gemini", "copilot", "cursor", "opencode"}:
        home = base if agent == "gemini" else Path.home()
        paths.insert(0, home / ".agents/skills/bgg-research")
    if agent == "antigravity":
        paths.append(Path.home() / ".gemini/antigravity/skills/bgg-research")
    for path in paths:
        if path.is_symlink() or path.exists():
            status = "installed" if path.is_dir() and path.samefile(source) else "conflict"
            return {"agent": agent, "path": str(path), "status": status}
    return {"agent": agent, "path": str(target), "status": "missing"}


def _reuse_claude(entries, source, list_only):
    # OpenCode 默认扫描 Claude 的个人目录，同时写入两处会产生同名警告。
    if any(
        os.environ.get(key, "").lower() in {"true", "1"}
        for key in ("OPENCODE_DISABLE_CLAUDE_CODE", "OPENCODE_DISABLE_CLAUDE_CODE_SKILLS")
    ):
        return
    item = next((e for e in entries if e["agent"] == "opencode"), None)
    if not item or item["status"] != "missing":
        return
    path = Path.home() / ".claude/skills/bgg-research"
    planned = any(e["agent"] == "claude" and e["path"] == str(path) for e in entries)
    if (planned and not list_only) or (path.is_dir() and path.samefile(source)):
        item.update(path=str(path), status="installed")


def _link(entries, source):
    for entry in entries:
        if entry["status"] == "conflict":
            path = entry["path"]
            raise ValueError(
                tr(
                    f"The Skill path is already in use. No changes were made to {path}.",
                    f"Skill 路径已被占用，未覆盖 {path}",
                )
            )
    # 只撤回本次创建且仍指向当前安装的链接，不删除已有文件或目录。
    created = []
    try:
        for entry in entries:
            if entry["status"] == "installed":
                continue
            target = Path(entry["path"])
            target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            try:
                target.symlink_to(source, target_is_directory=True)
                created.append(target)
            except FileExistsError:
                if not target.is_dir() or not target.samefile(source):
                    raise
            entry["status"] = "installed"
    except (OSError, KeyboardInterrupt):
        for target in reversed(created):
            if target.is_symlink() and os.readlink(target) == str(source):
                target.unlink(missing_ok=True)
        raise


def skill(agents=(), *, list_only=False, all_agents=False):
    source = _ROOT if _STANDALONE else _ROOT / "skills/bgg-research"
    required = ("SKILL.md", "scripts/bgg", "scripts/bggcli/cli.py", "assets/chrome/manifest.json")
    if source.resolve() != source or not all((source / name).is_file() for name in required):
        raise ValueError(
            tr("Could not find the bundled bgg-research Skill.", "未找到随包分发的 bgg-research Skill。")
        )
    selected = agents or (AGENTS if list_only or all_agents else ("codex",))
    entries = [_entry(agent, source) for agent in dict.fromkeys(selected)]
    _reuse_claude(entries, source, list_only)
    if not list_only:
        _link(entries, source)
        if not agents and not all_agents:
            # 保留原有 bgg setup skill --json 的结构。
            return {"skill": entries[0]["path"]}
    return {"skills": entries}


def install(component, **options):
    if sys.platform != "darwin":
        raise ValueError(
            tr(
                "Setting up the BGG Chrome extension or Agent Skill requires macOS.",
                "安装 BGG 的 Chrome 扩展或 AI Skill 需要 macOS。",
            )
        )
    return {"chrome": chrome, "skill": skill}[component](**options)
