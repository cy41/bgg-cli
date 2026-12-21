"""中英文上手指南与命令参考共用一套可执行示例。"""

import contextlib
import io
import re
import shlex
from pathlib import Path
from unittest import TestCase
from xml.etree import ElementTree

from bggcli.arguments import globals_and_command
from bggcli.cli import parser

_ROOT = Path(__file__).resolve().parents[1]
_GUIDES = (("README.zh-CN.md", "README.md"), ("docs/reference.zh-CN.md", "docs/reference.en.md"))


def examples(text):
    # 只检查可复制的命令块和表格，正文可能只提到部分参数。
    for line in text.splitlines():
        if line.startswith(("bgg ", "npm ")):
            yield line
        elif line.startswith("|"):
            yield from re.findall(r"`(bgg [^`]+)`", line)


class ReadmeTests(TestCase):
    def test_examples(self):
        cli = parser()
        for chinese, english in _GUIDES:
            commands = list(examples((_ROOT / chinese).read_text()))
            self.assertTrue(commands)
            translated = list(examples((_ROOT / english).read_text()))
            # 参考页示范导入本地文件，列名和版本名随语言变化。
            if english == "README.md":
                self.assertEqual(commands, translated)
            else:
                self.assertEqual([c.split()[1] for c in commands], [c.split()[1] for c in translated])
            for command in dict.fromkeys(commands + translated):
                if command.startswith("bgg "):
                    with self.subTest(command=command):
                        _, args = globals_and_command(shlex.split(command)[1:])
                        if "--help" in args:
                            with (
                                contextlib.redirect_stdout(io.StringIO()),
                                self.assertRaises(SystemExit) as ex,
                            ):
                                cli.parse_args(args)
                            self.assertEqual(ex.exception.code, 0)
                            continue
                        parsed = cli.parse_args(args)
                        self.assertTrue(parsed.cmd or parsed.version)

    def test_local_links(self):
        for name in (
            *_GUIDES[0],
            *_GUIDES[1],
            "CHECKS.md",
            "CHANGELOG.md",
            "skills/bgg-research/SKILL.md",
        ):
            source = _ROOT / name
            for link in re.findall(r"\]\(([^)]+)\)", source.read_text()):
                if link.startswith("https://"):
                    continue
                with self.subTest(source=name, link=link):
                    path, _, anchor = link.partition("#")
                    target = source.parent / path if path else source
                    self.assertTrue(target.is_file())
                    if target.suffix == ".svg":
                        self.assertEqual(
                            ElementTree.parse(target).getroot().tag, "{http://www.w3.org/2000/svg}svg"
                        )
                    if anchor:
                        headings = re.findall(r"^#+ (.+)$", target.read_text(), re.M)
                        ids = [re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings]
                        self.assertIn(anchor, ids)
