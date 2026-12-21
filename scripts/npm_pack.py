"""在临时目录构建 npm 发布包，避免公开私有仓库元数据和机器上的测试记录。"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import package as bundle

ROOT = bundle.ROOT


def online_links(text, name, versioned_package, files):
    # npm 首页没有可访问的 Git 仓库，所有站内文档和图片都指向本次发布版本。
    def replace(match):
        link = match[1]
        if link.startswith(("https://", "#")):
            return match[0]
        relative, sep, anchor = link.partition("#")
        path = Path(os.path.normpath(name.parent / relative))
        if path == Path("README.zh-CN.md"):
            path, sep, anchor = Path("README.md"), "#", anchor or "简体中文"
        if path not in files:
            raise SystemExit(f"{name} 引用了包外文件 {relative}")
        host = "cdn.jsdelivr.net/npm" if path.suffix == ".svg" else "unpkg.com"
        return f"](https://{host}/{versioned_package}/{path}{sep}{anchor})"

    return re.sub(r"\]\(([^)]+)\)", replace, text)


def readme(files):
    # 保留英文页完整的横幅和徽章，中文从语言导航开始，两处都可直接切换。
    english = files[Path("README.md")].read_text(encoding="utf-8")
    chinese = files[Path("README.zh-CN.md")].read_text(encoding="utf-8")
    _, nav, body = chinese.partition("[English](README.md)")
    if not nav or "[简体中文](README.zh-CN.md)" not in english:
        raise SystemExit("请核对中英文 README 的语言切换链接。")
    english = english.replace("](README.zh-CN.md)", "](#简体中文)")
    return f"{english.rstrip()}\n\n# 简体中文\n\n[English](#quick-start){body}"


def main():
    data = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    runtime = dict(bundle.sources(bundle.RUNTIME))
    manifest = json.loads(runtime[Path("chrome/manifest.json")].read_text(encoding="utf-8"))
    if data["version"] != manifest["version"]:
        raise SystemExit("请先统一 CLI 和扩展版本。")
    files = {bundle.SKILL / name: path for name, path in bundle.portable(runtime).items()}
    files.update(runtime)
    files.pop(Path("scripts/install.sh"))
    files.update(bundle.sources(bundle.PUBLIC_DOCS))
    # 测试、构建命令只在源码工作区运行。
    data.pop("scripts", None)
    # npm 会选中最后匹配的 README.*。中文已合入主页，包内只留一个入口。
    data["files"].remove("README.zh-CN.md")
    package = f"{data['name']}@{data['version']}"
    out = ROOT / "output/release"
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp:
        stage = Path(tmp)
        for name, source in files.items():
            if name == Path("README.zh-CN.md"):
                continue
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if name.suffix == ".md" and str(name) in bundle.PUBLIC_DOCS:
                text = readme(files) if name == Path("README.md") else source.read_text(encoding="utf-8")
                path.write_text(online_links(text, name, package, files), encoding="utf-8")
            else:
                shutil.copyfile(source, path)
            path.chmod(bundle.mode(name))
        (stage / "package.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        subprocess.run(
            ["npm", "pack", "--offline", "--ignore-scripts", "--json", "--pack-destination", out],
            cwd=stage,
            check=True,
        )


if __name__ == "__main__":
    main()
