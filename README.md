# BGG CLI

简体中文 · [English](README.en.md) · [命令参考](docs/reference.zh-CN.md) · [实测记录](CHECKS.md)

在 macOS 终端查询 [BoardGameGeek](https://boardgamegeek.com/) 的桌游资料，下载规则书和卡表，按页检索 PDF，把卡牌、版图和配件原图整理成离线图册。非官方工具。

| 你想做什么 | 需要安装 |
| --- | --- |
| 查游戏、组件、文件列表，下载原图或检索本地资料 | [CLI](#用-npm-安装-cli) |
| 下载需要登录的 BGG 附件 | CLI 和 [Chrome 扩展](#复用-chrome-登录状态下载附件) |
| 在 Codex 中用自然语言完成上述操作 | 再加 [bgg-research Skill](#在-codex-中使用-skill) |

## 用 npm 安装 CLI

需要 macOS、Node.js 18.17+ 和 npm、Python 3.9+、Git 及 Apple 命令行工具（缺少时运行 `xcode-select --install`）。请使用当前用户可写的 npm 全局目录。

仓库目前为私有，npm 直接从 GitHub 安装。先确认 Git 能通过 HTTPS 读取本仓库。使用 GitHub CLI 的用户可通过 `gh auth login` 和 `gh auth setup-git` 配置访问。

```sh
npm install -g git+https://github.com/cy41/bgg-cli.git
bgg --version
bgg search 'Grand Austria Hotel' --exact
```

搜索应返回 2015 年的[《奥地利大饭店》基础版](https://boardgamegeek.com/boardgame/182874/grand-austria-hotel)。**游戏编号是 `182874`**。[英文规则书](https://boardgamegeek.com/filepage/155409/official-english-rules)和[按号卡表](https://boardgamegeek.com/filepage/223537/all-staff-and-guest-cards-sorted-by-number)各有独立的**文件页编号 `155409` 和 `223537`**。

### 不登录也能用

| 任务 | 命令 |
| --- | --- |
| 游戏资料与机制 | `bgg game 182874` |
| 组件、尺寸与材质 | `bgg components 182874` |
| 查前三页英文规则 | `bgg rules 182874 --lang en --pages 3` |
| 筛选卡表 | `bgg files 182874 --kind cards --pages 5` |
| 核对附件版本 | `bgg file 155409` |
| 下载一张原图 | `bgg images 182874 --image 3232424` |
| 下载整个图库，或中断后续传 | `bgg images 182874 --all --download` 或 `bgg images 182874 --resume` |
| 校验本地图册，输出浏览入口和清单 | `bgg images 182874 --local` |

图册位于 `~/.local/share/bgg-cli/games/182874/images/`。打开 `index.html` 浏览，代码可读取 `manifest.json`。标题和标签只用于初筛，查看[分类复核和纠正方法](docs/reference.zh-CN.md#原图续传与分类)。

## 复用 Chrome 登录状态下载附件

首次配置需要 Chrome 116+。运行以下命令为当前用户注册本机通信程序，复制输出的扩展目录。

```sh
bgg setup chrome
```

![在 Chrome 中加载扩展，在同一份个人资料中登录 BGG，最后通过 bgg status 核对连接](docs/images/auth.zh-CN.svg)

1. 在普通窗口进入 `chrome://extensions`，开启**开发者模式**，点**加载已解压的扩展程序**。按 ⌘⇧G 粘贴刚才的目录，选择该文件夹。
2. 在同一 Chrome 个人资料中[登录 BGG](https://boardgamegeek.com/login)。已登录可跳过，不用保留 BGG 标签页。
3. 运行 `bgg status --json`。确认 `mode` 为 `background`、`session` 为 `signed_in`，且 `extension_version` 至少为 `1.4.0`。

下载时请保持一个 Chrome 普通窗口打开。只有联网下载 BGG 附件时，扩展才会新建一个后台标签页，下载结束自动关闭。你主动接管该页时，扩展会保留它。CLI 不接收密码、Cookie 或临时下载链接。

### 下载并核对客人牌数量

```sh
bgg get 155409 --game 182874 --kind rules --json
bgg get 223537 --game 182874 --kind cards --json
bgg find 182874 'Guest cards' --kind rules
```

本次核对的英文规则书第 **2** 页列出 **56 张客人牌**。多版本附件先用 `bgg file` 核对，再给 `get` 指定 `--index 1` 等序号。结果中 `cached: true` 表示复用了本地文件，强制联网加 `--refresh`。

**连接问题**　`guest` 时登录网站，`unavailable` 时检查 Chrome 和扩展，`verification_required` 时按网站提示验证。`bgg logout` 暂停当前资料库的网页访问，`bgg login` 恢复访问，两者都保留 Chrome 中的登录状态。[更多状态和退出码](docs/reference.zh-CN.md#登录与附件)

## 在 Codex 中使用 Skill

```sh
bgg setup skill
```

命令将随包的 Skill 链接到 `~/.codex/skills/bgg-research`，如设置了 `CODEX_HOME` 则使用其下的 `skills/`。新开一个 Codex 对话，试试这条指令。

> 用 $bgg-research 核对《奥地利大饭店》基础版有多少张客人牌。比对英文规则书和按号卡表，注明文件名、页码和来源。把卡牌、版图、配件原图分类归档，给我离线图册路径。

## 更新与开发

- 升级时在相同 npm 前缀下重跑安装命令。扩展有更新时，在 `chrome://extensions` 重载原扩展，再查 `bgg status`。已有源码或独立 Skill 安装时沿用原路径，避免重复注册。
- 在源码目录运行 `npm test` 做离线测试，`npm pack` 生成可用 `npm install -g ./cy41-bgg-cli-1.4.0.tgz` 安装的包。当前未发布到公共 npm 仓库。
- `bgg --help` 列出全部命令。用 `--json` 获取结构化结果。公开查询也可用获批应用的 [BGG XML API](https://boardgamegeek.com/using_the_xml_api)，附件下载仍使用 Chrome 登录状态。

规则、图片及玩家投稿的权利归各自权利人。随游戏分发素材前，请核对授权和 [BGG 使用条款](https://boardgamegeek.com/terms)。
