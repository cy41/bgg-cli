#!/bin/bash
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd -P)"
cd "$root"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,9) else "需要 Python 3.9 或更新版本")'
runtime="$root"
skill="$root/skills/bgg-research"
if [[ -f "$root/SKILL.md" && -f "$root/assets/chrome/manifest.json" ]]; then
    runtime="$root/scripts"
    skill="$root"
fi
bin="$HOME/.local/bin"
skills="${CODEX_HOME:-$HOME/.codex}/skills"
check_link() {
    if [[ -L "$2" && "$(readlink "$2")" == "$1" ]]; then return; fi
    if [[ -e "$2" || -L "$2" ]]; then
        printf "路径已被占用，未覆盖 %s\n" "$2" >&2
        exit 1
    fi
}
install_link() {
    python3 - "$1" "$2" <<'PY'
import os
import sys
from pathlib import Path

source, destination = sys.argv[1], Path(sys.argv[2])
try:
    destination.symlink_to(source)
except FileExistsError:
    if not destination.is_symlink() or os.readlink(destination) != source:
        raise SystemExit(f"路径已被占用，未覆盖 {destination}") from None
PY
}
check_link "$runtime/bgg" "$bin/bgg"
if [[ ! "$skill" -ef "$skills/bgg-research" ]]; then
    check_link "$skill" "$skills/bgg-research"
fi
if [[ "$runtime" == "$root" && -f scripts/package.py ]]; then
    python3 -B scripts/package.py --sync-skill
fi
if [[ "$(uname)" == Darwin ]]; then
    if [[ -L scripts || -L scripts/bgg-native || ! -f scripts/bgg-native ]]; then
        printf '缺少可注册的 bgg-native 文件\n' >&2
        exit 1
    fi
    chmod u+x scripts/bgg-native
    python3 -B scripts/register.py
    if command -v swiftc >/dev/null; then
        cd "$runtime"
        mkdir -p output/bin
        swiftc bggcli/ocr.swift -o output/bin/ocr
        swiftc bggcli/public.swift -o output/bin/public
        swiftc -O bggcli/review.swift -o output/bin/review
    fi
fi
chmod u+x "$runtime/bgg"
mkdir -p "$bin" "$skills"
install_link "$runtime/bgg" "$bin/bgg"
if [[ ! "$skill" -ef "$skills/bgg-research" ]]; then
    install_link "$skill" "$skills/bgg-research"
fi
printf '已安装 %s\n已启用 %s\n' "$bin/bgg" "$skills/bgg-research"
