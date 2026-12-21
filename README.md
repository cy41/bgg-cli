# BGG 桌游资料库

用命令行搜索桌游、核对组件、查规则和文件、下载附件与原图。已归档资料可离线检索。

**只有联网下载 BGG 附件时，扩展才会临时打开一个后台标签页。** 它复用 Chrome 的登录状态，不抢焦点，结束后自动关闭未被接管的临时页。公开查询、登录检查、缓存命中和原图下载都不开标签页。

## 直接试用

以[《奥地利大饭店》](https://boardgamegeek.com/boardgame/182874/grand-austria-hotel)为例。**182874 是游戏编号，155409 是文件页编号。**

```sh
bgg search 'Grand Austria Hotel' --exact
bgg game 182874
bgg components 182874
bgg rules 182874 --lang en --pages 3
bgg file https://boardgamegeek.com/filepage/155409/official-english-rules
bgg images 182874 --image 3232424
bgg images 182874 --local
```

给 Codex 的示例请求

> 用 $bgg-research 核对《奥地利大饭店》基础版有多少张客人牌。查英文规则和按号卡表，标明各自的文件与页码，检查本地表是否漏号或重号。

[配套 Skill](skills/bgg-research/SKILL.md) · [实测记录](CHECKS.md)

## 安装

在 macOS 上安装 Python 3.9 或更新版本和 Apple 命令行工具。两个发行包选一个，升级时沿用原安装目录。

**只装 Skill**。将 `bgg-research.zip` 解压到 `~/.codex/skills/`，保留其中的 `bgg-research` 目录。包内已含 CLI、本机通信程序、扩展及验收脚本，无需额外插件。

```sh
cd ~/.codex/skills/bgg-research
bash scripts/install.sh
~/.local/bin/bgg file 155409 --json
```

**完整项目**。需要修改源码或运行测试时，将 `bgg-cli.zip` 解压到主目录后运行一次。

```sh
cd ~/bgg-cli
./scripts/install.sh
~/.local/bin/bgg file 155409 --json
```

两种安装都会设置 `~/.local/bin/bgg` 和 Codex 的 `bgg-research`，并注册当前用户的 [Chrome 本机通信程序](https://developer.chrome.com/docs/extensions/develop/concepts/native-messaging)。保留源码目录。若终端找不到简写命令，可直接用 `~/.local/bin/bgg`。已打开的 Codex 对话可能需要新开对话才会发现 Skill。

公开查询不需要 Chrome、扩展或辅助功能权限。网页使用独立的无窗口 WebKit，结束时丢弃会话。已获批准的 [BGG XML API2](https://boardgamegeek.com/wiki/page/BGG%20XML%20API2) 应用可通过环境变量 `BGG_TOKEN` 提供令牌，`search` 和 `game` 会优先用它。用 `--via web` 或 `--via api` 指定来源。[官方认证说明](https://boardgamegeek.com/using_the_xml_api)

## 复用 Chrome 登录状态下载附件

下载时，已登录 BGG 的 Chrome 116+ 个人资料需要有一个普通窗口。无需常驻 BGG 网页或逐份确认附件。

- **首次加载时**，进入 `chrome://extensions`，打开「开发者模式」，点「加载已解压的扩展程序」，按 ⌘⇧G 输入安装时显示的目录。独立 Skill 选 `~/.codex/skills/bgg-research/assets/chrome`，完整项目选 `~/bgg-cli/chrome`。只在一个个人资料中加载一份「BGG 桌游资料库」。[Chrome 安装图解](https://developer.chrome.com/docs/extensions/get-started/tutorial/hello-world)
- **升级扩展后**，运行 `bgg status --json` 查看实际版本。更新后如版本未生效，在 `chrome://extensions` 找到原扩展，点一次「重新加载」。也可以明确授权 Codex 直接加载或更新扩展。
- **日常使用时**，确认 `extension_version` 至少为 1.4.0、`mode=background`、`session=signed_in`。这些字段仅确认扩展连接和主站登录，附件权限由 BGG 决定。多附件先查 `bgg file`，再用 `--index` 指定从 1 开始的序号。登录失效或站点要求人工验证时，由本人在 Chrome 中处理。

```sh
bgg status --json
bgg get 155409 --game 182874 --refresh --json
bgg get 155409 --game 182874 --json
bgg get 223537 --game 182874 --refresh --json
bgg find 182874 'Guest cards' --source bd8876eaa18c
```

`--refresh` 强制联网，下载失败会报错。去掉它后优先复用校验通过的唯一匹配副本。**登录成功和查到文件名都不能证明已下载。** 以 `bgg get` 的 JSON 结果为准。

| 结果 | 含义 |
| --- | --- |
| `via=chrome-extension` 且 `cached=false` | 本次通过 Chrome 下载并归档了 BGG 附件。`duplicate=true` 表示内容与已有文件相同 |
| `via=cache` 且 `cached=true` | 本地 SHA-256 一致，此次没有重新下载 |
| `via=webkit` | 通过临时 WebKit 读取了公开网页 |
| `via=https` | 通过出版商等公开来源的直链下载 |

### 复核《奥地利大饭店》

在完整项目或独立 Skill 根目录运行 `python3 -B scripts/verify_session.py`。[验收脚本](scripts/verify_session.py) 确认后台模式和登录有效后，通过同一条 Chrome 本机连接依次强制下载英文规则 155409 和按号卡表 223537，逐份核对来源、字节数、SHA-256 和缓存。只检查规则书与第 2 页内容时，改用 `python3 -B scripts/verify_rules.py`。两个脚本都会实际联网。

### 状态与处理

| `bgg status --json` 返回 | 处理 |
| --- | --- |
| `hint` 提示重新加载扩展 | CLI 检测到旧版本。更新原目录，在 `chrome://extensions` 重新加载一次，再核对版本、模式和登录状态 |
| `session=guest` | 在启用扩展的 Chrome 个人资料中[登录 BGG](https://boardgamegeek.com/login)，再重试 |
| `session=verification_required` | 无法确认登录。先核对站点提示，明确要求验证时由本人完成 |
| `session=unavailable` | 扩展未连接。检查 Chrome 是否运行、扩展是否启用，首次加载使用返回的 `extension` 目录 |
| `session=disconnected` | 本资料库已主动断开。需要恢复时运行 `bgg login` |

`bgg logout` 暂停当前资料库访问 BGG 网页和 Chrome 会话。`bgg login` 恢复连接并重新检查状态。两条命令都不会改动浏览器里的账号登录状态。

### 后台下载如何工作

1. CLI 先核对公开文件页和目标版本。联网下载时，[后台脚本](chrome/worker.js) 在现有普通窗口中用 `chrome.tabs.create` 创建一个 `active: false` 的标签。它会短暂出现在标签栏，扩展不会把窗口或标签切到前台。若没有可用的普通窗口，下载会停止。
2. 扩展通过 `chrome.scripting` 在自己创建的文件页中隔离运行，等待 BGG 显示下载链接。它核对游戏、文件页、附件序号、文件名和附件编号，只使用页面实际给出的完整下载入口，不直接调用链接签发服务。随后检查最终下载地址与实际字节数。
3. 下载成功、失败或超时后，扩展只关闭本次创建且仍由它管理的临时页。如果你选中临时页、把它移到其他窗口或改作他用，扩展会保留该页。

[扩展](chrome/manifest.json) 申请 `nativeMessaging`、`scripting` 和 `boardgamegeek.com`、`s3.amazonaws.com` 的站点权限，不申请广泛的 `tabs` 权限。Chrome 自行使用登录会话，扩展不读取 Cookie，CLI 不接收密码或临时下载链接。附件通过当前 macOS 用户专属的 `~/.local/share/bgg-cli/bridge.sock` 传输，不监听 TCP 端口，也不写入系统下载目录。

## 下载和整理原图

图册只保存 BGG 详情页 Downloads 中明确标注为 original 的版本。每张图都检查所属游戏、图片编号、原图域名、文件签名和像素尺寸，原始字节不做转码。图片页走临时、无窗口的 WebKit，不读取 Chrome 会话，不会自动切回 Chrome。

| 用途 | 命令 |
| --- | --- |
| 列出游戏概览中的图片 | `bgg images 182874` |
| 直接下载一张原图 | `bgg images 182874 --image 3232424` 或把编号换为图片详情页链接 |
| 下载概览里的参考图 | `bgg images 182874 --download` |
| 查指定图库页 | `bgg images 182874 --page 2` |
| 从整库标题里筛选前 10 条 | `bgg images 182874 --all --match cards --limit 10` |
| 下载整个公开图库 | `bgg images 182874 --all --download` |
| 离线核对上次清单与缺图编号 | `bgg images 182874 --progress --json` |
| 继续上一次批量下载 | `bgg images 182874 --resume` |
| 离线校验并更新图册 | `bgg images 182874 --local --json` |
| 生成离线缩略图对照表 | `bgg images 182874 --review`，只看待分类加 `--review other` |
| 复核并调整图片分类 | `bgg images 182874 --categorize 2649932,2649933 boards` |

`--page` 和 `--all` 控制列表范围，默认只查概览。图库当前每页最多 36 张。先筛标题，后应用数量限制。标题可能省略或截断，关键词命中数不能用作牌表数量。大批量按序获取，完成一张就归档一次。中断可用 `--resume` 续传，使用上一次批量下载时保存的编号和公开页面清单。下次批量下载会替换清单，单图与离线操作不会。想包含新增投稿，重新运行 `--all --download`。遇到访问限制或验证会停止，不使用预览图代替原图。

本地目录默认为 `~/.local/share/bgg-cli/games/182874/images/`。用浏览器打开 `index.html`，按类别、标题、作者或编号搜索，点缩略图后可用左右方向键切换，Esc 关闭。打开原图可查看完整尺寸。点击 BGG 原帖才会访问外站。开发脚本可以读取 `manifest.json` 的 images，清单顶层 count 统计来源编号，unique_count 按文件内容去重，duplicate_groups 给出重复编号组。每条包含相对路径 path、图片 ID、BGG 原帖、尺寸、分类、SHA-256、复核标记 reviewed，以及页面可读时的作者、标签与权利说明。资料缺失时需回到原帖核对。

分类代码为 `cards` 卡牌、`boards` 版图、`components` 配件、`play` 对局、`box` 包装、`aids` 规则速查、`storage` 收纳、`extras` 周边和 `other` 待分类。标题和标签仅作初筛，实际分类用 `--review` 看图后调整。每页最多 36 张，带编号和类别，不裁切画面。原件在内容指纹目录，分类目录是可独立使用的副本。请预留两份原图的空间。重复归档校验两份文件，手动编辑过的副本会保留。图册和清单可随分类目录一起移动。

## 查找、下载和检索

| 要做的事 | 命令 |
| --- | --- |
| 搜游戏名，区分扩展 | `bgg search 'Grand Austria Hotel' --exact` |
| 查机制和设计者 | `bgg game 182874` |
| 查前三页英文规则 | `bgg rules 182874 --lang en --pages 3` |
| 从第 2 页找两页卡表 | `bgg files 182874 --kind cards --page 2 --pages 2` |
| 查勘误或按标题搜索 | `bgg files 182874 --kind errata` 或 `bgg files 182874 --match staff` |
| 查配置、实物材质、尺寸 | `bgg components 182874` |
| 查附件版本、日期和语言 | `bgg file 223537` |
| 下载指定附件 | `bgg get 223537 --game 182874 --index 1 --kind cards` |
| 导入本地资料 | `bgg add 182874 ./guests.tsv --kind cards --edition '基础版'` |
| 指定版本与页码来源 | `bgg find 182874 'Guest cards' --source bd8876eaa18c --json` |
| 查扫描页或图片 | `bgg find 182874 'staff' --kind cards --ocr` |
| 核对单副牌的连续编号 | `bgg check-cards ./guests.tsv --column 牌号 --range 49 104` |

拿到出版商明确提供的公开文件直链后可直接下载。例如 [Lookout 官方页面](https://www.lookout-spiele.de/en/games/grandaustriahotel.html)列出了不同版本的规则，归档时请记录版本。

```sh
bgg fetch 182874 'https://www.lookout-spiele.de/upload/en_grandaustriahotel.html_Rules_GrandAustriaHotel_EN.pdf' --kind rules --edition 'Lookout 英文规则'
```

## 资料边界

- 文件列表按网页顺序展示，默认一页，`--pages` 最多连续查 5 页。标题分类仅用于初筛，支持 `rules cards aid errata pnp image other`。无结果时可取消分类、改用标题关键词或继续翻页。网页展示的机制和图片可能只是部分结果。社区组件清单缺失时应回查指定版本的规则书。
- 网页适配基于 BGG 英文界面。站点验证、加载超时、页面改版或附件权限都可能导致失败。下载受阻时不会切到前台重试。多附件先查 `file` 再指定 `--index`。下载被阻止时仍可归档有权使用的本地文件，运行 `bgg add 182874 文件路径 --from-page 155409` 补录来源。手动补录和出版商版本单独记账。
- 资料库默认在 `~/.local/share/bgg-cli/games/游戏ID/`，可用 `BGG_HOME` 替换资料根目录。同游戏按 SHA-256 去重，不同内容分别保留。再次 `get` 优先用缓存，检查新版加 `--refresh`。每份资料的 `source.json` 记录来源与时间，不保存预览签名链接。每个文件最多 128 MiB，支持 PDF、图片、ZIP、常见 Office Open XML 文件、CSV、TSV、Markdown 和文本。压缩包不自动解压，Office 文件不自动执行或转文本。
- `find` 检索 PDF 原生文字与 UTF-8 表格、文本，保留 PDF 物理页序。文本表格整体算一页。可选 `--ocr` 使用本机 Apple Vision，识别没有文字层的 PDF 页和 PNG、JPEG，结果独立缓存。OCR 数字、图标、颜色和卡牌对应关系需对照原页。默认返回 10 条，`--limit` 上限 500。文件指纹前缀以 `bgg list` 为准。
- 所有命令支持 `--json`，运行错误写入标准错误。退出码 0 为成功，1 为运行异常，2 为参数错误，3 为牌表不合格，4 为没有文件可供检索，5 为图册不完整，6 表示 status 或 login 未能确认登录（状态 JSON 仍在标准输出）。主动断开后 status 返回 0，仍需核对 mode 和 session。图片下载检查 selected、downloaded、cached、failed、remaining，离线校验检查 invalid。牌号检查涵盖闭区间、重号、越界和异常行，不验证卡面效果。
- 资料用于个人研究。归档公开图片只用于参考，图册可能含不同版本、扩展和玩家自制件。商业使用或随产品分发前请核对来源和授权。[BGG 网站条款](https://boardgamegeek.com/terms) · [XML API 使用条款](https://boardgamegeek.com/wiki/page/XML%20API%20Terms%20of%20Use)

## 同步及打包

在完整项目目录中使用以下命令。仅需分发 Skill 时取第二条生成的 ZIP。打包从源码重新生成 Skill 内的运行文件，不复制游戏资料、会话、原生编译产物和下载记录。目标文件必须尚不存在。

```sh
python3 scripts/package.py --sync-skill
python3 scripts/package.py bgg-research.zip --skill
python3 scripts/package.py bgg-cli.zip
```
