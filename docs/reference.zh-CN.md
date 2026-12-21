# BGG CLI 命令参考

[安装与登录](../README.zh-CN.md) · 简体中文 / [English](reference.en.md)

用 `bgg --help` 查看命令，用 `bgg images --help` 查看某个命令的选项。下文以[《奥地利大饭店》](https://boardgamegeek.com/boardgame/182874/grand-austria-hotel)基础版为例。

| 对象 | 编号 | 用在哪 |
| --- | --- | --- |
| 游戏 | `182874` | `game`、`components`、`rules`、`files`、`images` 及本地资料库 |
| [英文规则](https://boardgamegeek.com/filepage/155409/official-english-rules) | `155409` | `file`、`get` |
| [按号卡表](https://boardgamegeek.com/filepage/223537/all-staff-and-guest-cards-sorted-by-number) | `223537` | `file`、`get` |
| [单张图片](https://boardgamegeek.com/image/3232424/grand-austria-hotel) | `3232424` | `images 182874 --image 3232424` |

## 界面语言

CLI 默认使用英文，不跟随系统语言。运行 `bgg language --json` 查看当前语言 `locale`、生效来源 `source` 和已保存的偏好 `saved`。

| 范围 | 示例 | 效果 |
| --- | --- | --- |
| 单次命令 | `bgg --locale zh status` | 本次用中文查看连接状态 |
| 终端或脚本 | `BGG_LOCALE=en bgg status` | 临时覆盖已保存的偏好 |
| 当前资料库 | `bgg language zh` | 后续使用简体中文 |
| 切回英文 | `bgg language en` | 保存英文偏好 |
| 重置 | `bgg language reset` | 清除保存的偏好 |

优先级从高到低依次是 `--locale`、`BGG_LOCALE`、`$BGG_HOME/.locale` 中的偏好和默认英文。资料库默认位于 `~/.local/share/bgg-cli/`。参数可放在子命令之前或之后，`zh-CN` 与 `zh` 等效。

`bgg --locale zh rules 182874 --lang en` 用中文界面查英文规则。原始标题、文件内容、路径、JSON 字段名和状态码保持不变。`error`、`hint` 和 `reason` 等提示文字跟随界面语言，脚本请判断结构化字段和退出码。

## 助手 Skill

```sh
bgg setup skill --list --json
bgg setup skill claude gemini
bgg setup skill claude gemini --list
```

第一条命令只查看所有安装路径。第二条把随包的 Skill 链接到指定助手的个人目录。第三条只检查选中的助手。无参数的 `bgg setup skill` 仍安装到 Codex，JSON 保留 `skill` 字段。指定助手、使用 `--list` 或 `--all` 时返回 `skills` 数组，每项包含 `agent`、`path` 和 `status`。

| 客户端 | 名称 | `bgg-research/` 的默认上级目录 | 可选环境变量 |
| --- | --- | --- | --- |
| [Codex](https://developers.openai.com/codex/skills) | `codex` | `~/.codex/skills/` | `CODEX_HOME` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `claude` | `~/.claude/skills/` | `CLAUDE_CONFIG_DIR` |
| [Gemini CLI](https://geminicli.com/docs/cli/skills/) | `gemini` | `~/.gemini/skills/` | `GEMINI_CLI_HOME` |
| [GitHub Copilot](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-skills) | `copilot` | `~/.copilot/skills/` | `COPILOT_HOME` |
| [Cursor](https://cursor.com/docs/context/skills) | `cursor` | `~/.cursor/skills/` | — |
| [OpenCode](https://opencode.ai/docs/skills/) | `opencode` | `~/.config/opencode/skills/` | `XDG_CONFIG_HOME` |
| [Antigravity](https://antigravity.google/docs/skills/) | `antigravity` | `~/.gemini/config/skills/` | — |

`GEMINI_CLI_HOME` 指向 `.gemini/` 的上级目录，`XDG_CONFIG_HOME` 指向 `opencode/` 的上级目录。安装时与启动助手时请使用相同的环境变量。

- `installed` 表示路径已指向当前安装包。新开会话刷新列表。可在 Claude Code 里用 `/skills`，或在终端运行 `gemini skills list`、`copilot skill list`、`opencode debug skill`。客户端设置和项目内的同名 Skill 也会影响实际加载结果。
- `missing` 表示尚未链接，可按上表指定助手。`--all` 也会给未安装的客户端创建目录。兼容的助手会复用已有的 `~/.agents/skills/bgg-research` 链接。OpenCode 默认可复用 Claude Code 的入口。
- `conflict` 表示路径已有其他文件、目录或链接。先确认原安装的来源。CLI 会在写入前检查所选路径，保留已有安装。

能在本机运行命令的助手可以在 Skill 目录使用 `python3 -B scripts/bgg --version`。独立 ZIP 用户可解压到固定位置，在 `bgg-research/` 中执行 `python3 -B scripts/bgg setup skill claude gemini`，无需启用 Codex 或 Chrome。纯网页聊天和远程终端无法直接使用这台 Mac 上的 Chrome 连接。

## 查询公开资料

```sh
bgg search 'Grand Austria Hotel' --exact
bgg game 182874 --via web
bgg components 182874
bgg rules 182874 --lang en --pages 3
bgg files 182874 --page 2 --pages 2 --kind cards
bgg files 182874 --match staff --pages 5
bgg file 155409
```

- `search` 和 `game` 默认使用无窗口 WebKit。为[获批应用](https://boardgamegeek.com/using_the_xml_api)设置 `BGG_TOKEN` 后优先使用 XML API2。可用 `--via web` 或 `--via api` 指定来源。下载 BGG 附件单独使用 Chrome 登录状态。
- `--page` 指起始页，`--pages` 指连续读取的页数，默认 1，最多 5。上例从第 2 页查到第 3 页。若 JSON 的 `next` 有值，从 `page` 的下一页继续。
- `rules` 和 `files` 支持 `--lang en`、`--lang zh` 或网页上的完整语言名。标题分类可能遗漏资料，可用 `files --match` 按标题片段补查。文件类型有 `rules`、`cards`、`aid`、`errata`、`pnp`、`image`、`other`。
- 网页解析依赖 BGG 英文界面。社区组件表可能混有不同版本，或同时列出总数与分项。核对材质、数量和尺寸时请查目标版本的规则书。

## 登录与附件

```sh
bgg get 155409 --game 182874
bgg file 223537
bgg get 223537 --game 182874 --index 1 --kind cards
```

`file` 和 `get` 也接受 BGG 文件页链接。`--game` 校验归属。一个页面有多个附件时，先查 `file` 再按列表选 `--index`，从 1 开始。请核对日期和语言，序号 1 未必是最新版。

查询公开资料、下载原图和命中本地缓存都跳过登录。联网下载附件时，`get` 会检查 Chrome 中的 BGG 登录状态。只想连接时用 `bgg login`。两条命令在连接不可用时都会自动注册本机通信程序，等待扩展重连。CLI 不接收密码或 Cookie。

### 按需恢复与后台续期

**默认按需恢复。** 需要登录的操作或状态检查遇到游客状态时，CLI 会先静默复查，确认仍为游客后才提示登录。1.8 及以上版本的扩展可以先在后台请求 BGG 首页再确认，无需打开标签页。旧版扩展会再次检查登录状态。人机验证、拒绝访问、限流和网络错误单独提示。

**后台续期需主动开启。** 运行一次 `bgg keepalive on` 启用，用 `bgg keepalive` 查看设置，用 `bgg keepalive off` 关闭。此设置作用于当前 macOS 用户共享的 Chrome 连接。在默认资料库运行 `bgg logout` 也会暂停后台检查。

1.8 及以上版本的本机通信程序会在开启功能或建立连接约 5 秒后检查一次，之后空闲时约每 2 小时检查一次。是否续期、延长多久由 BGG 决定。只使用现有连接，无需另装后台服务，不会启动 Chrome、开标签页或弹系统通知。

| `bgg keepalive --json` 的状态 | 含义 |
| --- | --- |
| `off` | 定期检查已关闭 |
| `waiting` | 等待兼容连接。旧版本机程序会在下次正常启动 Chrome 时更新 |
| `scheduled` | 等待首次检查 |
| `active` | 上次检查确认已登录，无法确定到期时间 |
| `deferred` | 遇到网络错误，推迟到下个周期再查 |
| `paused` | 已断开、未登录、需要验证、访问受限或限流。下次检查确认已登录后恢复 |

只有需要登录或主动查询登录状态的命令才会提示重新登录。在旧版扩展上，`--wait 0` 跳过第二次检查。

### 等待登录

让命令保持运行，按提示完成操作。检测到扩展已连接、BGG 已登录后，命令会自动继续。

| 运行方式 | `login` 和 `get` 的等待时间 |
| --- | --- |
| 交互式终端 | 默认最多等 180 秒，等待扩展连接及登录 |
| `--json` 或非交互式终端 | 默认最多等 6 秒，只等扩展重连 |
| `--wait 秒数` | 覆盖默认时长。使用 `--wait 0` 只检查一次 |

等待时间只针对连接和人工登录步骤，与登录有效期、后台检查间隔无关。下载本身可能耗时更长。

```sh
bgg login --wait 0 --json
bgg get 155409 --game 182874 --wait 180 --json
```

命令结束时才输出最终 JSON。脚本可读取 `next_action` 判断下一步，向用户显示本地化的 `hint`。登录状态从标准输出读取，下载受阻等运行错误从标准错误读取。若命令已经退出，按提示操作后再运行原命令。

### 检查连接

`bgg status --json` 不开标签页即可检查当前登录状态。`bgg logout` 暂停当前资料库的网页访问，保留 Chrome 里的 BGG 登录状态。主动断开后，只有 `bgg login` 才会恢复访问。

| `session` 或提示 | 处理 |
| --- | --- |
| `signed_in` | `mode=background` 且 `extension_version` 至少为 `1.4.0` 时扩展已就绪。具体附件仍需 BGG 授权 |
| `guest` | 在启用扩展的 Chrome 个人资料中[登录 BGG](https://boardgamegeek.com/login) |
| `verification_required` | 在同一 Chrome 个人资料中按 BGG 提示完成验证 |
| `unavailable` | 打开 Chrome 116+ 普通窗口，启用扩展。首次加载时在 `chrome://extensions` 开启**开发者模式**，点**加载已解压的扩展程序**，选择 CLI 提示的目录 |
| `disconnected` | 运行 `bgg login` 重连当前资料库 |
| 提示重新加载 | 在 `chrome://extensions` 重新加载原扩展 |

手动注册或核对扩展目录时，在原安装位置使用 `bgg setup chrome`。若注册路径冲突，CLI 会保留已有注册。若收到 `next_action=open_window`，请打开一个 Chrome 普通窗口，再次执行下载命令。

仅联网下载 BGG 附件时，扩展才在已有普通窗口创建一个非活动标签。结束后自动关闭。如果你选中、移动到其他窗口或改用该页，扩展会停止并保留它。遇到拒绝访问或限流时先停止请求。HTTP 403 本身不能说明需要重新登录。

文件页超时且尚未给出下载链接时，只有扩展确认临时页已清理，CLI 才会自动再试一次。已开始传输、要求验证、拒绝访问或用户接管标签页时均不会自动重试。

### 判断本次是否联网

`get` 优先复用唯一匹配且 SHA-256 校验通过的副本。加 `--refresh` 强制重新下载，失败时会报错。用 `--json` 核对结果。

| 字段 | 含义 |
| --- | --- |
| `via=chrome-extension` 且 `cached=false` | 本次已通过 Chrome 下载附件。`duplicate=true` 指同样的内容已在库中 |
| `via=cache` 且 `cached=true` | 复用本地副本 |
| `via=webkit` 或 `via=xmlapi2` | 来自公开网页或 XML API2 的查询结果 |
| `via=https` | 通过 `fetch` 从公开直链下载 |

## 离线检索与牌表核对

```sh
bgg list 182874 --kind rules
bgg find 182874 'Guest cards' --source bd8876eaa18c --json
bgg find 182874 'staff' --kind cards --ocr --limit 20
```

`--source` 接受 `list` 中可唯一匹配的 SHA-256 前缀。上例指向[英文规则书](https://boardgamegeek.com/filepage/155409/official-english-rules)，第 2 页列出 56 张客人牌。若手头版本不同，请换成本地指纹。

`find` 保留 PDF 物理页码，把 UTF-8 表格或文本视为一页。默认返回 10 条，`--limit` 上限 500。`--ocr` 用本机 Apple Vision 识别无文本的 PDF 页和 PNG、JPEG，结果单独缓存。自动处理时请核对 `skipped`、`truncated` 和每条命中的 `ocr`，尤其注意数字与图标。

已有本地资料时，可执行以下命令。将文件路径和列名换成自己的值。

```sh
bgg add 182874 ./guests.tsv --kind cards --edition '基础版'
bgg check-cards ./guests.tsv --column 牌号 --range 49 104 --json
bgg add 182874 ./rules.pdf --kind rules --from-page 155409
```

省略 `--column` 时，先找 `牌号` 列，再找 `id` 列。两种界面语言的查找顺序相同。`check-cards` 接受 UTF-8 CSV 或 TSV，按含首尾的范围检查缺号、重号、越界和异常行。49 至 104 共 56 个编号。卡牌数值和效果仍需单独核实。`--from-page` 记录手工提供的来源。

`fetch` 接受出版商等公开来源的 HTTPS 文件直链。请根据[出版商页面](https://www.lookout-spiele.de/en/games/grandaustriahotel.html)核对版本。

```sh
bgg fetch 182874 'https://www.lookout-spiele.de/upload/en_grandaustriahotel.html_Rules_GrandAustriaHotel_EN.pdf' --kind rules --edition 'Lookout EN'
```

## 原图、续传与分类

| 操作 | 命令 |
| --- | --- |
| 列出游戏概览中的图片 | `bgg images 182874` |
| 列出图库第 2 页 | `bgg images 182874 --page 2` |
| 从整库标题筛出前 10 条匹配项 | `bgg images 182874 --all --match cards --limit 10` |
| 下载一张原图，也可传图片详情页链接 | `bgg images 182874 --image 3232424` |
| 下载概览中的图片 | `bgg images 182874 --download` |
| 下载整个公开图库 | `bgg images 182874 --all --download` |
| 离线核查上次批量清单 | `bgg images 182874 --progress --json` |
| 只补上次清单中未通过校验的图片 | `bgg images 182874 --resume` |
| 生成待分类缩略图对照表 | `bgg images 182874 --review other` |
| 将本地两张图归为版图 | `bgg images 182874 --categorize 2649932,2649933 boards` |
| 离线校验并重建图册 | `bgg images 182874 --local --json` |

- 仅下载详情页明确标记为 original 的图片。校验游戏、图片编号、来源域名、文件格式和像素尺寸，保存原始字节。`--match` 在 `--limit` 前执行。标题可能被截断，同一张牌也可能有多张照片。核对牌数请以规则书或牌表为准。
- 批量下载逐张归档，每次新建批次会替换该游戏的选图清单。单图与离线操作保留原清单。用 `--progress` 核对 `plan`、`verified`、`missing`。续传沿用原清单，新增投稿需重新执行 `--all --download`。
- 标题和标签用于初筛。`--review` 不带分类时生成全部缩略图，每页最多 36 张。只对已下载且通过校验的图片使用 `--categorize`。类别有 `cards` 卡牌、`boards` 版图、`components` 配件、`play` 对局、`box` 包装、`aids` 速查、`storage` 收纳、`extras` 周边和 `other` 待分类。
- 批量下载的 JSON 中，`selected` 是选中数，`downloaded` 是新下载数，`cached` 是缓存命中数，`failed` 列出失败项，`remaining` 只统计尚未尝试的图片。离线校验另查 `invalid`。

## 资料库与输出

默认目录为 `~/.local/share/bgg-cli/games/182874/`。设置 `BGG_HOME` 可更换 `games/` 的上级目录。同一游戏内按 SHA-256 去重，`source.json` 记录来源与归档时间。单文件上限 128 MiB。支持 PDF、图片、ZIP、DOCX、XLSX、PPTX、CSV、TSV、Markdown 和纯文本。压缩包和 Office 文件只归档。

- `images/index.html` 是离线图册，可按类别、标题、作者或编号筛选。打开缩略图后用左右方向键切换，Esc 关闭。分类文件是独立副本，请为原件与副本预留空间。
- `images/manifest.json` 中的 `images[].path` 相对于图册目录。`count` 统计图片编号，`unique_count` 按内容去重，`duplicate_groups` 列出重复组。每条记录含来源、尺寸、分类、`sha256` 和人工复核标记 `reviewed`。作者、标签与权利说明可能缺失。

图库可能包含扩展和玩家自制件。将图片用于设计参考，分发前请回原帖核对授权。参阅 [BGG 网站条款](https://boardgamegeek.com/terms) 与 [XML API 使用条款](https://boardgamegeek.com/wiki/page/XML%20API%20Terms%20of%20Use)。

### 脚本与退出码

`--json` 将结果写入标准输出。运行错误写入标准错误。脚本应同时检查退出码和返回字段。

| 退出码 | 含义 |
| --- | --- |
| 0 | 命令完成。`status` 主动断开后也可返回 0，请检查 `session` |
| 1 / 2 | 运行错误 / 参数错误 |
| 3 | `check-cards` 发现牌号或行格式异常 |
| 4 | `find` 跳过全部候选文件。可检索但无匹配时检查 `hits` |
| 5 | `images` 返回不完整的图册或下载结果 |
| 6 | `status` 未能确认登录，或 `login` 仍需操作。请读取标准输出中的结果 |
| 130 | 用户中断 |

## 从源码打包

在 Git 工作区根目录执行。修改 CLI 或扩展后先同步随包的 Skill，再检查和打包。测试使用临时目录，不需要登录 BGG。

```sh
python3 -B scripts/package.py --sync-skill
npm test
npm run pack:public
```

- `npm run pack:public` 在 `output/release/` 中生成 `.tgz` 安装包。
- npm 包内含 CLI、Chrome 扩展和 [Skill](../skills/bgg-research/SKILL.md)。安装包本身不会注册扩展或写入助手目录。请按[首次配置](../README.zh-CN.md)分别启用。
- 如需独立分发，用 `python3 -B scripts/package.py bgg-research.zip --skill` 生成独立 Skill，用 `python3 -B scripts/package.py bgg-cli.zip` 生成含测试的源码包。请指定新的输出文件名。
- 已使用源码或独立 Skill 安装时，在原目录运行 `bash scripts/install.sh` 可一起安装本机通信程序、CLI 和 Codex Skill。保留这个目录，将 `~/.local/bin` 加入 `PATH`。不要再为同一 Chrome 个人资料注册另一份安装。
