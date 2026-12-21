#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -B -m unittest discover -s tests -v
if [[ "$(uname)" == Darwin ]] && command -v swiftc >/dev/null; then
    for source in bggcli/*.swift; do
        swiftc -typecheck "$source"
    done
fi
# 只对临时资料库做命令级检查，不唤起浏览器。
python3 - <<'CHECK'
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

with TemporaryDirectory() as work:
    os.environ['BGG_HOME'] = str(Path(work)/'bgg')
    table = Path(work)/'table.tsv'
    table.write_text('牌号\t名称\n49\t甲\n50\t乙\n',encoding='utf-8')
    def run(*args):
        return json.loads(subprocess.check_output(['./bgg', *args, '--json']))
    run('add','123',table,'--kind','cards')
    assert run('check-cards',table,'--range','49','50')['ok']
    assert run('find','123','甲','--kind','cards')['hits'][0]['page'] == 1
print('离线校验通过')
CHECK
