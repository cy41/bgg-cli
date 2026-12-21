"""从同一份源码生成完整项目或独立 Skill。仅收录明确列出的文件。"""

import argparse
import os
import tempfile
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SKILL = Path("skills/bgg-research")
PUBLIC_DOCS = (
    "README.md",
    "README.zh-CN.md",
    "LICENSE",
    "CHANGELOG.md",
    "docs/reference.en.md",
    "docs/reference.zh-CN.md",
    "docs/images/banner.svg",
    "docs/images/badges.svg",
    "docs/images/auth.en.svg",
    "docs/images/auth.zh-CN.svg",
)
SOURCE = (
    "AGENTS.md",
    *PUBLIC_DOCS,
    "package.json",
    "CHECKS.md",
    "ruff.toml",
    ".gitignore",
    "tests/*.py",
    "scripts/*.py",
    "scripts/*.sh",
)
RUNTIME = (
    "bgg",
    "bggcli/__init__.py",
    "bggcli/api.py",
    "bggcli/arguments.py",
    "bggcli/auth.py",
    "bggcli/cards.py",
    "bggcli/catalog.js",
    "bggcli/cli.py",
    "bggcli/direct.py",
    "bggcli/documents.py",
    "bggcli/files.js",
    "bggcli/gallery.html",
    "bggcli/gallery.py",
    "bggcli/i18n.py",
    "bggcli/images.py",
    "bggcli/keepalive.py",
    "bggcli/library.py",
    "bggcli/native.py",
    "bggcli/ocr.py",
    "bggcli/ocr.swift",
    "bggcli/originals.py",
    "bggcli/pages.py",
    "bggcli/pages.swift",
    "bggcli/public.py",
    "bggcli/public.swift",
    "bggcli/review.py",
    "bggcli/review.swift",
    "bggcli/setup.py",
    "bggcli/web.py",
    "chrome/manifest.json",
    "chrome/worker.js",
    "chrome/filepage.js",
    "scripts/bgg-native",
    "scripts/install.sh",
    "scripts/register.py",
    "scripts/verify_rules.py",
    "scripts/verify_session.py",
)


def sources(patterns):
    for pattern in patterns:
        matches = sorted(ROOT.glob(pattern))
        if not matches:
            raise SystemExit("缺少文件 " + pattern)
        for path in matches:
            name = path.relative_to(ROOT)
            if not path.is_file() or path.resolve() != path:
                raise SystemExit("拒绝打包非普通文件 " + str(name))
            yield name, path


def portable(runtime):
    files = dict(sources(("LICENSE",)))
    for name, path in runtime.items():
        if name.parts[0] == "chrome":
            name = Path("assets") / name
        elif name.parts[0] != "scripts":
            name = Path("scripts") / name
        files[name] = path
    for name, path in sources([str(SKILL / p) for p in ("SKILL.md", "agents/openai.yaml")]):
        files[name.relative_to(SKILL)] = path
    return files


def mode(path):
    # 某些解压工具会丢失可执行位。
    return 0o755 if path.name in {"bgg", "bgg-native", "install.sh", "check.sh"} else 0o644


def sync(files):
    for name, path in files.items():
        target = ROOT / SKILL / name
        if path == target:
            continue
        if target.resolve() != target or target.is_symlink():
            raise SystemExit(f"拒绝同步到链接 {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        data = path.read_bytes()
        if (
            target.exists()
            and target.read_bytes() == data
            and target.stat().st_mode & 0o777 == mode(path)
        ):
            continue
        with tempfile.TemporaryDirectory(dir=target.parent) as work:
            staged = Path(work) / name.name
            staged.write_bytes(data)
            staged.chmod(mode(path))
            os.replace(staged, target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path, nargs="?")
    parser.add_argument("--skill", action="store_true", help="只打包可独立安装的 Skill")
    parser.add_argument("--sync-skill", action="store_true", help="同步项目内 Skill 的脚本与扩展")
    args = parser.parse_args()
    if not args.target and (args.skill or not args.sync_skill):
        parser.error("请提供新 ZIP 的目标路径")
    runtime = dict(sources(RUNTIME))
    files = portable(runtime)
    if args.sync_skill:
        sync(files)
    if not args.target:
        return
    if args.skill:
        prefix = SKILL.name
    else:
        prefix = "bgg-cli"
        files = {SKILL / name: path for name, path in files.items()}
        files.update(runtime)
        files.update(sources(SOURCE))
    target = args.target.expanduser().absolute()
    with ZipFile(target, "x") as bundle:
        for name, path in sorted(files.items()):
            info = ZipInfo.from_file(path, prefix / name)
            info.external_attr = (0o100000 | mode(path)) << 16
            bundle.writestr(info, path.read_bytes(), compress_type=ZIP_DEFLATED)
    print(target)


if __name__ == "__main__":
    main()
