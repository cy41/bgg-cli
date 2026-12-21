# Contributing to BGG CLI

[English guide](../README.md) · [简体中文指南](../README.zh-CN.md)

## Run the checks

Use macOS with Python 3.9+, Node.js 18.17+, npm and Apple Command Line Tools. From the project root, run the CLI directly and test offline. These commands need no BGG account.

```sh
./bgg --help
npm test
node --test .github/scripts/*.test.mjs
```

Edit the CLI in `bggcli/` and the Chrome extension in `chrome/`. Update the Skill instructions in [SKILL.md](../skills/bgg-research/SKILL.md). After changing shared code, run `python3 -B scripts/package.py --sync-skill` and include the generated copies in your pull request.

## Report a bug or propose a fix

- Include the smallest reproducible command, the expected result and what happened. For Chrome issues, include the extension version.
- Use synthetic fixtures. Remove account details, cookies, tokens, signed URLs and local paths from reports. Keep downloaded rulebooks, photos and personal libraries out of Git.
- Add a regression test for a fix. Keep English and Chinese examples in sync. Distinguish offline tests, simulated Chrome responses and live downloads in your test notes.

## 中文

在 macOS 项目根目录执行上面的命令即可离线测试，无需登录 BGG。修改 `bggcli/`、`chrome/` 等共享源码后，运行 `python3 -B scripts/package.py --sync-skill`，一并提交生成的副本。请同步更新双语示例，为修复补充回归测试，注明哪些结果来自离线、模拟或真实下载。

报告问题时附上最小复现命令、预期结果和实际结果。涉及 Chrome 时注明扩展版本。测试使用模拟数据。请移除账号、Cookie、令牌、临时链接和个人路径，勿提交下载的规则书、照片或本地资料库。
