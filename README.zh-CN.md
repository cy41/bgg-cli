![BGG CLI — 在终端查阅 BoardGameGeek](docs/images/banner.svg)

[![npm v1.8.0 · macOS · Chrome 116+ · MIT](docs/images/badges.svg)](https://www.npmjs.com/package/@cy41/bgg-cli)

[English](README.md) · **简体中文** · [AI 使用案例](#ai-使用案例) · [命令参考](docs/reference.zh-CN.md) · [更新日志](CHANGELOG.md)

在 macOS 终端查询 [BoardGameGeek](https://boardgamegeek.com/) 规则书，按页核对牌数，把卡牌、版图和配件原图整理成离线图册。BGG CLI 是非官方工具。

## 快速开始

```sh
npm install -g @cy41/bgg-cli
bgg --version
bgg search 'Grand Austria Hotel' --exact
```

需要 macOS、Node.js 18.17+ 和 npm、Python 3.9+ 及 Apple 命令行工具（缺少时运行 `xcode-select --install`）。请使用当前用户可写的 npm 全局目录。安装包内含 Chrome 扩展和 [AI Skill](#在-ai-助手中使用)，可按需启用。

### 切换界面语言

CLI 默认使用英文。运行 `bgg language zh` 为当前资料库保存简体中文偏好，`bgg language en` 切回英文。用 `bgg language` 查看当前设置，`bgg language reset` 清除已保存的偏好。

```sh
bgg --locale zh --help
bgg --locale zh rules 182874 --lang en
```

`--locale` 只切换本次命令的界面语言，`--lang` 筛选 BGG 资料的语言。上例用中文界面查英文规则。脚本中可用 [`BGG_LOCALE`](docs/reference.zh-CN.md#界面语言) 覆盖已保存的偏好。

## 查阅《奥地利大饭店》

[2015 年基础版](https://boardgamegeek.com/boardgame/182874/grand-austria-hotel)的游戏编号是 **182874**。查询公开资料和下载原图都不需要登录 BGG。

| 任务 | 命令 |
| --- | --- |
| 游戏资料与机制 | `bgg game 182874` |
| 组件、尺寸与材质 | `bgg components 182874` |
| 查前三页英文规则 | `bgg rules 182874 --lang en --pages 3` |
| 筛选卡表 | `bgg files 182874 --kind cards --pages 5` |
| 核对附件版本 | `bgg file 155409` |
| 下载一张原图 | `bgg images 182874 --image 3232424` |
| 归档整个图库 | `bgg images 182874 --all --download` |
| 断点续传或离线校验 | `bgg images 182874 --resume` · `bgg images 182874 --local` |

在 `~/.local/share/bgg-cli/games/182874/images/` 打开 `index.html` 浏览图册，也可用代码读取 `manifest.json`。标题和标签只用于初筛，查看[分类复核和纠正方法](docs/reference.zh-CN.md#原图续传与分类)。

## 用 Chrome 下载附件

一条命令获取[英文规则书](https://boardgamegeek.com/filepage/155409/official-english-rules)。

```sh
bgg get 155409 --game 182874
```

![运行一次命令，自动检查 Chrome 登录状态并保存规则书](docs/images/auth.zh-CN.svg)

本地已有校验通过的副本时，无需启动 Chrome。联网下载时请保留一个 Chrome 116+ 普通窗口。CLI 会复用 BGG 登录状态，必要时先在后台尝试恢复。只有 BGG 仍确认你是游客时，才会提示登录。

只有终端提示时，才需要执行对应操作。

- **加载扩展**　在 `chrome://extensions` 开启**开发者模式**，点**加载已解压的扩展程序**，按 ⌘⇧G 粘贴终端显示的目录并选中。
- **登录或验证**　在同一 Chrome 个人资料中[打开 BGG](https://boardgamegeek.com/login)，按网站提示完成操作。

在交互式终端里，命令默认最多等 3 分钟，检测到就绪后自动继续。扩展会自动关闭临时后台标签，除非你接管该页。[连接排查与脚本用法](docs/reference.zh-CN.md#登录与附件)

### 可选的后台续期

运行一次 `bgg keepalive on` 即可启用[后台检查](docs/reference.zh-CN.md#按需恢复与后台续期)。连上 Chrome 后先检查一次，之后空闲时约每 2 小时尝试续期，不开标签页，也不弹通知。是否延长登录时间由 BGG 决定。用 `bgg keepalive` 查看状态，用 `bgg keepalive off` 关闭。

### 客人牌一共有多少张？

获取[按号卡表](https://boardgamegeek.com/filepage/223537/all-staff-and-guest-cards-sorted-by-number)，再检索刚才保存的规则书。

```sh
bgg get 223537 --game 182874 --kind cards
bgg find 182874 'Guest cards' --kind rules
```

规则书第 2 页列出 **56 张客人牌**，卡表编号为 49 到 104。要重新下载，给 `bgg get` 加上 `--refresh`。

## 在 AI 助手中使用

按需把同一份 `bgg-research` Skill 链接到 Mac 上的一个或多个助手。例如同时启用 Claude Code 和 Gemini CLI，再查看各助手的安装状态。

```sh
bgg setup skill claude gemini
bgg setup skill --list
```

| 助手 | 安装 | 使用或检查 |
| --- | --- | --- |
| Claude Code | `bgg setup skill claude` | 输入 `/bgg-research` 和问题 |
| Gemini CLI | `bgg setup skill gemini` | 运行 `/skills reload`，再直接提问 |
| Codex | `bgg setup skill` | 在新对话中使用 `$bgg-research` |
| GitHub Copilot | `bgg setup skill copilot` | 在终端运行 `copilot skill list` |
| Cursor | `bgg setup skill cursor` | 在斜杠菜单中查找 `bgg-research` |
| OpenCode | `bgg setup skill opencode` | 在对话中指定使用 `bgg-research` |
| Antigravity | `bgg setup skill antigravity` | 在对话中指定使用 `bgg-research` |

助手需要能在本机运行终端命令。各助手共用同一资料库和 Chrome 连接。要为全部受支持的助手安装，用 `bgg setup skill --all`。详见[安装路径与排查](docs/reference.zh-CN.md#助手-skill)。

### AI 使用案例

在助手中启用 `bgg-research` 后，可以直接复制下面任一条提问。

**核对牌数**

> 下载《奥地利大饭店》基础版的英文规则书和按号卡表。客人牌一共有多少张？标出规则书的 PDF 页码，再用卡面印刷编号核对总数。

**把规则写成测试用例**

> 《奥地利大饭店》基础版里，客人的订单已经满足，却没有合适的空房可入住，该怎么处理？给我两条测试用例，写明初始状态、操作和预期结果。引用规则书页码，标出需要自行假设的地方。

**离线检查本地卡表**

> 只用本地资料，把 `guests.csv` 的 `id` 列与已保存的《奥地利大饭店》客人牌清单逐一比对。列出缺号、重复和多出的牌号，保留原文件不变。

**整理美术参考图册**

> 下载《奥地利大饭店》（182874）图库里所有可用的原图，按卡牌、版图、配件等主题归档。给我离线图册链接，列出下载失败和分类存疑的图片。

## 帮助与更新

- `bgg --help` 列出全部命令。加 `--json` 获取结构化结果。离线指南位于 `$(npm root -g)/@cy41/bgg-cli/docs/`。
- 升级时在相同 npm 前缀下重跑安装命令。如有提示，请在 `chrome://extensions` 重载原扩展。已有源码或独立 Skill 安装时请沿用原路径。

## 许可证

软件采用 [MIT](LICENSE) 许可证。规则书、图片及玩家投稿的权利归各自权利人。分发素材前请核对授权及 [BGG 使用条款](https://boardgamegeek.com/terms)。
