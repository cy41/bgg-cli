![BGG CLI — 在终端查阅 BoardGameGeek](docs/images/banner.svg)

[![npm v1.6.0 · macOS · Chrome 116+ · MIT](docs/images/badges.svg)](https://www.npmjs.com/package/@cy41/bgg-cli)

[English](README.md) · **简体中文** · [命令参考](docs/reference.zh-CN.md) · [更新日志](CHANGELOG.md)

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

首次使用时运行以下命令注册本机通信程序，复制输出的扩展目录。

```sh
bgg setup chrome
```

![加载扩展、登录 BGG 并检查连接](docs/images/auth.zh-CN.svg)

1. 在 Chrome 116+ 普通窗口进入 `chrome://extensions`，开启**开发者模式**，点**加载已解压的扩展程序**。按 ⌘⇧G 粘贴目录，选择该文件夹。
2. 在同一 Chrome 个人资料中[登录 BGG](https://boardgamegeek.com/login)。已有登录状态可跳过，无需保留 BGG 标签。
3. 运行 `bgg status --json`，确认 `session=signed_in`、`mode=background` 且 `extension_version` ≥ 1.4.0。

下载时请保留一个 Chrome 普通窗口。扩展会创建临时后台标签，完成后自动关闭。你接管该页时，扩展会保留它。CLI 不接收密码或 Cookie。[排查连接问题](docs/reference.zh-CN.md#登录与附件)

### 客人牌一共有多少张？

下载[英文规则书](https://boardgamegeek.com/filepage/155409/official-english-rules)和[按号卡表](https://boardgamegeek.com/filepage/223537/all-staff-and-guest-cards-sorted-by-number)时，使用各自的文件页编号。

```sh
bgg get 155409 --game 182874 --kind rules --json
bgg get 223537 --game 182874 --kind cards --json
bgg find 182874 'Guest cards' --kind rules
```

规则书第 2 页列出 **56 张客人牌**，卡表编号为 49 到 104。返回 `cached: true` 表示已复用校验通过的本地文件，加 `--refresh` 强制联网下载。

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

> 用 bgg-research 核对《奥地利大饭店》基础版有多少张客人牌。注明规则书页码，与按号卡表交叉核对。

助手需要能在本机运行终端命令。各助手共用同一资料库和 Chrome 连接。要为全部受支持的助手安装，用 `bgg setup skill --all`。详见[安装路径与排查](docs/reference.zh-CN.md#助手-skill)。

## 帮助与更新

- `bgg --help` 列出全部命令。加 `--json` 获取结构化结果。离线指南位于 `$(npm root -g)/@cy41/bgg-cli/docs/`。
- 升级时在相同 npm 前缀下重跑安装命令。扩展有更新时，在 `chrome://extensions` 重载原扩展。已有源码或独立 Skill 安装时请沿用原路径。

## 许可证

软件采用 [MIT](LICENSE) 许可证。规则书、图片及玩家投稿的权利归各自权利人。分发素材前请核对授权及 [BGG 使用条款](https://boardgamegeek.com/terms)。
