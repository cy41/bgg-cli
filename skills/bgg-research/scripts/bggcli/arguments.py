"""按当前命令的语言显示 argparse 帮助与参数错误。"""

import argparse
import re
import sys

from .i18n import tr


class _Formatter(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):
        super().add_usage(
            usage, actions, groups, prefix if prefix is not None else tr("usage: ", "用法 ")
        )


def _diagnostic(message):
    # 只处理 argparse 生成的模板，不替换用户输入的词语或文件名。
    argument = re.fullmatch(r"argument (.+?): (.+)", message)
    if argument:
        name, reason = argument.groups()
        return f"参数 {name} · {_diagnostic(reason)}"
    for prefix, label in (
        ("the following arguments are required: ", "缺少必填参数"),
        ("unrecognized arguments: ", "无法识别的参数"),
        ("not allowed with argument ", "不能与此参数同时使用"),
        ("expected one of ", "可选值"),
        ("invalid positive value: ", "需要正整数"),
        ("invalid int value: ", "需要整数"),
    ):
        if message.startswith(prefix):
            return f"{label} {message[len(prefix) :]}"
    if message.startswith("invalid choice: "):
        value = message[len("invalid choice: ") :].split(" (choose from")[0]
        return f"无效选项 {value}。使用 --help 查看可选值。"
    if message == "expected one argument":
        return "需要一个参数值。"
    count = re.fullmatch(r"expected (\d+) arguments?", message)
    if count:
        return f"需要 {count[1]} 个参数值。"
    if message.startswith("ignored explicit argument "):
        return "此选项不接受参数值。"
    return message


class Parser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs, add_help=False, allow_abbrev=False, formatter_class=_Formatter)
        self._positionals.title = tr("positional arguments", "位置参数")
        self._optionals.title = tr("options", "选项")
        self.add_argument(
            "-h", "--help", action="help", help=tr("Show this help and exit", "显示帮助并退出")
        )

    def error(self, message):
        self.print_usage(sys.stderr)
        text = tr(f"error: {message}", f"参数错误 · {_diagnostic(message)}")
        self.exit(2, f"{self.prog}: {text}\n")


def globals_and_command(argv):
    # 先取出跨子命令通用的选项。argparse 自动保留 -- 后的字面量。
    common = argparse.ArgumentParser(prog="bgg", add_help=False, allow_abbrev=False, exit_on_error=False)
    common.add_argument("--locale")
    common.add_argument("--json", action="store_true")
    return common.parse_known_args(argv)
