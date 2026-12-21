# BGG CLI 实测记录

本机使用 macOS。测试对象为 [Grand Austria Hotel 基础版](https://boardgamegeek.com/boardgame/182874/grand-austria-hotel)。升级时通过临时的 Chrome 扩展管理页重新加载原扩展，随后关闭管理页，恢复原标签。没有重开 BGG 专用页。日常命令和测试全程通过 CLI 运行，不操作浏览器界面。附件、账户信息、临时链接及本地资料库均不进入源码包。

## 1.8.0 后台会话检查与 AI 案例

- 使用 `bgg keepalive on` 启用后台检查。更新空闲的 BGG 本机通信程序后，扩展自动重连，`bgg keepalive --json` 从 `scheduled` 变为 `active`。随后 `bgg status --json` 确认 Chrome 中实际运行的是 1.4.0，返回 `background` 和 `signed_in`。本轮未启动 Chrome 或操作其界面，未重载扩展。
- 在新建的临时资料库运行 `python3 -B scripts/verify_session.py`。同一连接联网下载 155409 和 223537，大小分别为 1,380,744 和 60,593 字节。来源、SHA-256、第二次请求的缓存命中均通过。扩展确认临时页清理后才返回成功。未持续监测桌面焦点。
- 在新资料库检索 `Guest cards`，确认规则书第 2 页的 56 张客人牌。本地已有的客人牌 TSV 经 `bgg check-cards` 核验，49 到 104 共 56 行，编号检查通过。
- `./scripts/check.sh` 通过 235 项测试、Swift 类型检查及离线命令校验。使用模拟时钟和隔离的本机通信程序覆盖两小时间隔、暂停、禁用和旧扩展复查。1.8 扩展的无标签首页恢复、验证、拒绝与网络错误使用模拟响应测试。未修改真实账号的登录状态，未验证 BGG 是否实际延长过期时间。

## 1.6.0 多助手 Skill

在隔离的 macOS 用户目录中安装本地 npm 包。客户端只做本机技能发现，没有登录或发送模型请求。

| 客户端 | 核验 |
| --- | --- |
| Claude Code 2.1.353 | 校验实体 Skill 目录后，用本机初始化结果确认可调用 `/bgg-research` |
| Gemini CLI 0.74.1 | `gemini skills list` 显示已启用。合装、自定义目录和共享链接均无重名提示 |
| Codex CLI 0.177.3 | 本机 `skills/list` 从 0 条变为 1 条，作用域为用户，状态为已启用 |
| Copilot CLI 1.0.129 | `copilot skill list --json` 只发现 1 条，状态为已启用 |
| OpenCode 1.19.6 | `opencode debug skill --pure --print-logs` 返回 1 条，合装复用 Claude 路径，无重复警告 |
| Cursor、Antigravity | 核对全局安装目录、Skill 文件和随包 CLI，未打开图形界面验证菜单 |

- 系统 Python 和 Homebrew Python 各通过 212 项测试。7 个入口均可通过 `python3 -B scripts/bgg` 在离线样本中搜索。安装器的 `--list` 报告文件系统状态，客户端的实际发现结果须单独核验。
- 禁网、禁止写入的独立测试使用已有《奥地利大饭店》规则书和卡表核对客人牌。规则第 2 页有 56 张，卡表第 3–4 页的编号为 49–104，均与本地牌表一致。
- 本轮联网复测中 155409 通过实下和缓存校验。223537 返回临时页被接管，扩展停止并保留该页，未重复联网下载。上面的编号核对只使用已有副本。

## 1.4.0 临时后台标签实测

**2026 年 12 月 21 日在这台 Mac 上，规则书和按号卡表均从 BGG 实际下载成功。** 测试使用已安装的 Skill 和空白临时资料库，复用同一条 Chrome 本机连接。每次下载结束后再运行一次普通查询，均命中新下载的副本。两份文件与主库中已有的对应版本逐字节校验一致。

| 环节 | 本轮结果 |
| --- | --- |
| Chrome 和 `bgg status --json` | 管理页与 CLI 均显示 1.4.0，返回 `mode=background`、`session=signed_in` |
| `bgg search 'Grand Austria Hotel' --exact`、`game`、`components` | 无窗口联网确认基础版 182874，组件清单 38 行 |
| `bgg rules 182874 --lang en --pages 3`、`bgg files 182874 --pages 5` | 前 3 页英文规则候选 6 条。文件清单共 4 页 97 条，按分类筛出 17 条卡表候选 |
| `bgg file 155409` 和 `bgg file 223537` | 联网核对所属游戏、文件名和版本，各有 1 份英文附件 |
| [英文规则 155409](https://boardgamegeek.com/filepage/155409/official-english-rules) | 实下 1,380,744 字节。规则书物理第 2 页列出 56 张客人牌 |
| [按号卡表 223537](https://boardgamegeek.com/filepage/223537/all-staff-and-guest-cards-sorted-by-number) | 实下 60,593 字节。另查本地客人牌表 49 到 104 共 56 行，无缺号、重号、越界或异常行 |
| `bgg images 182874 --all --download` | 联网复核 14 页，共 493 个来源，主库命中 493 条，新增 0、失败 0，编号与上次清单完全一致 |
| `bgg images 182874 --image 3232424` | 在另一空库实下原图 1 张，37,524 字节，521 × 404，SHA-256 与主库相同 |
| `bgg images 182874 --local`、`--progress` | 离线复核 493 条已分类原图，490 份不同内容，缺失与损坏均为 0。卡牌 56、版图 124、配件 101，其他分类见下文 |

### 标签页和焦点

本次升级用 Chrome 内置扩展管理页重载已有扩展。重载期间该管理页被选中，随后已关闭并确认恢复此前标签。日常下载无需打开管理页。两次下载仅使用扩展创建的非活动文件页，下载前后这两份文件的标签数均为 0。脚本仅在文档隐藏且未获得焦点时读取链接，扩展监测临时标签的激活和移动，收到 Chrome 关闭确认后才报告成功。没有录屏或持续记录其他应用的焦点。

拒绝访问、登录失效、限流、用户点开或移动临时页、页面改作他用、超时和无法关闭等分支用模拟 Chrome 测试。未在用户浏览器中制造这些故障。若用户接管，扩展保留该页，中止本次归档。

### 复测方法

以下两条命令在项目根目录或独立 Skill 目录运行。第二条会重新下载两份附件。

```sh
bgg status --json
python3 -B scripts/verify_session.py
```

[验收脚本](scripts/verify_session.py) 要求实际运行的扩展版本至少为 1.4.0。先逐份执行 `get --refresh`，要求 `via=chrome-extension` 和 `cached=false`，再复核来源、序号、大小、完整 SHA-256、缓存和连接是否保持不变。两份文件的指纹见下文。

系统 Python 3.9.6 和 Homebrew Python 3.15.2 各通过 186 项测试。Swift 类型检查、无窗口 WebKit 的离线 DOM 读取、模拟 Chrome 与实际本机通信、Skill 校验和独立包安装均已验证。测试不需要读取 Chrome Cookie。图库英文分类中影响收纳与周边的单词边界已修正，保留手动复核分类。

## 1.3 历史实测

1.3.0 到 1.3.3 的无标签页方案能识别主站登录。1.3.3 直接申请两份附件的链接时均遇到 HTTP 403。1.4.0 移除了对签发服务的直接请求和对应站点权限，改为使用 BGG 正常文件页显示的下载入口。

## 1.2 历史实测

1.2.1 当时需要本人启用并保留专用页，以下结果均来自旧版。

| 操作 | 结果 |
| --- | --- |
| `bgg status --json` | Chrome 中实际运行的版本为 1.2.1，返回 `mode=dedicated`、`session=signed_in` |
| `python3 -B scripts/verify_session.py` | `same_bridge=true`。两次强制下载均为 `via=chrome-extension`、`cached=false`，每次随后查询均为 `via=cache`、`cached=true` |
| [155409 英文规则](https://boardgamegeek.com/filepage/155409/official-english-rules) | 1,380,744 字节，文件名 mfg3511_rules_v2_0.pdf，游戏、文件页、序号、大小与 SHA-256 全部符合预期 |
| [223537 按号卡表](https://boardgamegeek.com/filepage/223537) | 60,593 字节，游戏、文件页、序号、大小与 SHA-256 全部符合预期 |
| `bgg find 182874 'Guest cards' --source bd8876eaa18c` | 规则书物理第 2 页含 56 张客人牌 |
| Skill 自带的 `search`、`game`、`components`、`files --pages 5`、`rules --lang en --pages 3`、`file 155409` | 无窗口 WebKit 实时查到游戏 182874、组件 38 行、文件 4 页共 97 条、前 3 页英文规则候选 6 条、规则附件 1 个 |
| `bgg images 182874 --page 1`、`--progress` 和 `--local` | 联网读取第 1 页，站点总数 493。本地原图 493 条、490 份不同内容，缺失 0、损坏 0。本轮未重新下载图片 |

## 1.1 无窗口版历史实测

| 操作 | 本次结果 |
| --- | --- |
| `bgg search 'Grand Austria Hotel' --exact --via web` | 联网返回唯一精确结果，2015 年，182874 |
| `bgg game 182874 --via web` | 联网取得 2–4 人、60–120 分钟、2 位设计师及 5 项页面可见机制 |
| `bgg components 182874` | 联网取得社区 Wiki 的 38 行信息。列出 59 × 90 mm 卡牌、纸板版图、120 个木方块和 14 颗骰子等。总表和分项有重叠 |
| `bgg files 182874 --pages 5` | 联网读取 4 页后无下一页，合计 97 个文件页编号 |
| `bgg rules 182874 --page 3 --lang en` | 联网区分英文规则 155409 和规则澄清 196007 |
| `bgg file 155409`、`bgg file 223537` | 联网读到所属游戏、语言、文件名和日期。规则为 2017 年 11 月 12 日的 mfg3511_rules_v2_0.pdf，卡表为 2021 年 6 月 6 日版本 |
| `bgg status`、`bgg login`、`bgg logout` | 真实环境中扩展未连接，status 返回 unavailable 和退出码 6。临时库实测断开后为 disconnected，重连无扩展时仍为 unavailable。未让用户的 Chrome 退出网站 |
| `bgg get 155409 --game 182874 --refresh` | **未完成新的 BGG 下载**。网页元数据可读，Chrome 扩展未连接。命令返回失败，没有使用旧文件冒充成功 |
| `bgg get 155409 --game 182874 --json` | 本地命中，cached 为 true。原文件 1,380,744 字节，重新计算 SHA-256 一致 |
| `bgg fetch` 下载 [Lookout 出版商英文版](https://www.lookout-spiele.de/upload/en_grandaustriahotel.html_Rules_GrandAustriaHotel_EN.pdf) | 临时空库联网实下 4,675,618 字节，与已有 Lookout 文件一致，和 BGG 155409 的内容不同 |

### 1.1 单页模式的授权边界

已注册本机程序。扩展由本人在已登录的 Chrome 个人资料中[加载](README.zh-CN.md#用-chrome-下载附件)。BGG 文件页的无登录实测显示，成功返回的初始 HTML 不含附件标题及下载入口，正常渲染后才出现文件名。网页同时限制跨站嵌入。遇到相同情况，需要本人在目标文件页点击扩展图标核对。它只在内存中临时保留最近确认的一页。其他首次下载的动态附件也可能需要核对。该历史测试未验证真实 Chrome 会话，最新结果见文首。

本人完成扩展授权后，执行 `python3 scripts/verify_rules.py`。1.1 测试时在扩展未连接处按预期返回非零值。脚本强制刷新，校验来源、编号、原始字节数和完整 SHA-256，再检查第二次命中缓存、规则书第 2 页的客人牌数量。遇到新版本时会报出差异，保留文件供复查。

## 《奥地利大饭店》原图验收

本次快照来自 [BGG 游戏图库](https://boardgamegeek.com/boardgame/182874/grand-austria-hotel/images)。网站后续投稿可能改变排序和总数。

| 操作 | 实测结果 |
| --- | --- |
| 旧版首轮访问和中断续传 | 用日常 Chrome 核对 14 页共 493 个不同编号。前 33 张由 Chrome 界面取得原图入口。发现抢焦点后停止前台任务，剩余 460 张通过独立的无窗口 WebKit 完成，保留相同的校验规则。第 105 张后再次续传，命中 105 条，下载 388 条 |
| `bgg images 182874 --all --download --json` | 本次无窗口方式重查全部页面，图库总数与选中数均为 493，命中缓存 493，新下载 0，失败 0，剩余 0。重新读取的编号集合与初次清单相同 |
| `bgg images 182874 --progress` | 493 条通过双份 SHA-256 校验，分类复核 493，待补 0 |
| `bgg images 182874 --local --json` | 481 条 JPEG、12 条 PNG。493 条原帖对应 490 个不同文件，按 SHA-256 去重的原件总计 555,198,337 字节。编号对应的分类副本总计 557,562,037 字节。重复组为 4042254 与 4054902、5873667 与 5873668、6111665 与 6162599 |
| `bgg images 182874 --review --json` | 14 页本地缩略图，按主体复核。卡牌 56、版图 124、配件 101、包装 60、对局 97、规则速查 2、收纳 48、周边 5，待分类 0。按照片来源统计，含不同版本、扩展和玩家自制件，无法据此判断实体卡牌总数 |
| `bgg images 182874 --image 3232424` | 在临时空库用无窗口模式实下 [版本对照图](https://boardgamegeek.com/image/3232424/grand-austria-hotel)，521 × 404。SHA-256 为 `dd258aa471f3691960a0080bd82c00b67d693d4ba9c64bb96978c3d48dc4f5e3`，与批量归档一致 |
| 离线浏览 | 实际用无窗口 WebKit 打开本地 index.html，验证分页、卡牌分类、图片编号搜索、无结果提示、弹出原图、切换和关闭。图片与详情入口均可本地使用，回原帖需要联网 |

图册保留全部 493 个 BGG 来源链接。本次其中 383 条提取到作者，196 条提取到权利说明。缺少作者或权利说明时请回原帖核实，不能推定为可重用。分类是按缩略图中的主要对象整理的参考，未逐条鉴定版本或商业使用权。

一次重复联网核对时页面超时，CLI 停止并保留已有清单。随后本地 progress 与 resume 都核验 493 条，缺失 0。最后再次联网跑完 14 页，返回 493 个来源、失败 0、未处理 0。网页条数与页码是本次快照，新投稿可能改变排序。

## 文件指纹

前两份在 1.4.0 版中由已授权的 Chrome 扩展从 BGG 重新下载并校验，与先前归档一致。第三份为此前从出版商网站取得的独立版本。

```text
bd8876eaa18cd8d2ad3c8935d3db11d565fae2fdc24c865d90cfb99cafcf97c4  BGG 155409
e182a2349efd6c825b1ee77b0ac5aa0163c5970ab507ca9bcc6432b9404e94c3  BGG 223537
91689bbf0f5a82719019bab793b87ee684d5bb94df1ebcd5264d4668eb51b93d  Lookout
```

## 离线实测

- `bgg find 182874 'Guest cards' --source bd8876eaa18c` 命中规则书物理第 2 页，组件清单列出 56 张客人牌。
- `bgg check-cards guests.tsv --column 牌号 --range 49 104` 检查 56 行，没有缺号、重号、越界和异常行。另对归档文件核实编号按 49 到 104 递增。未逐张验证卡面属性与效果。
- 已安装的 bgg-research 指向仓库 Skill，更新后通过 skill-creator 验证器。
- `./scripts/check.sh` 可复跑离线测试、Swift 类型检查及临时目录中的 CLI 测试。已用系统 Python 3.9 和 Homebrew Python 3.15 运行单元测试。扩展模拟测试需本机 Node.js 18.17 或更高版本。

## 离线扩展测试历史记录与未测范围

- 使用本地合成 HTML、无窗口 WebKit 和模拟 Chrome API 验证站内链接、文件编号、文件名、多个版本、登录失败、站点验证、文件过大、传输中断、内容错配与失效确认。
- 在临时 HOME 让 CLI、真实本机通信进程和扩展 worker 传递超过 1 MiB 的合成数据，复核原始字节、指纹和缓存。Chrome 的 API 及服务器响应均为模拟，未接入用户账户。
- 未配置获批的 BGG_TOKEN，XML API 只验证了模拟响应、认证头、节流和失败路径。网页结构、会话权限和下载域名变化仍可能影响在线命令。

## 既有 OCR 验证与本次发布检查

- `bgg find 182874 staff --source d72ad8be --ocr` 在 Staff.pdf 第 1 页命中，并显示「OCR 待核」。四页分别识别出 1,228、1,694、1,463、1,922 个字符。额外生成的纯图片 PNG 在本机 Vision 完成检索。
- Orders.pdf 主要是图标和小数字。OCR 仅取得部分数字且有误识别，不能从这些数字推导每张卡的点单。应使用原件和已核对的结构化表。
- 发行 ZIP 在临时目录解压安装，检查入口、Skill、离线导入和检索。未在第二台 Mac 上测试。
