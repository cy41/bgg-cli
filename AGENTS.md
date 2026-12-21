# BGG CLI

- 公开查询与原图使用无窗口、非持久化 WebKit。游戏搜索和详情查询也可使用获批的 XML API。登录检查、缓存命中和离线操作均不开标签。命令和测试不得激活窗口、切换标签、使用辅助功能、打开调试端口或读取 Cookie。
- 仅联网下载 BGG 附件时，允许扩展在已有普通窗口创建一个非活动标签（`active: false`）。按本次创建返回的标签 ID 核对归属，只在该页隔离读取附件。成功、失败或超时都要清理。用户选中、移到其他窗口或改作他用后即停止管理，不强关。禁止操作用户原有标签。
- BGG 文件页按需渲染。等待页面给出完整下载链接，核对游戏、文件页、版本序号、名称、附件编号、最终地址和字节数。不得拼接链接或直接请求签发服务。禁止记录账号内容和临时链接，禁止在强制刷新失败后返回缓存。
- 按用户明确指令直接加载或重载扩展，随后用 `bgg status --json` 核对运行中的 `extension_version` 至少为 1.4.0、`mode=background`、`session=signed_in`。禁止用磁盘版本或旧连接替代验收。区分页面读取和附件传输失败，不能凭 HTTP 403 推断登录失效或需要验证码。
- 修改后跑 `./scripts/check.sh`。用 `python3 -B scripts/verify_session.py` 验证真实连续下载并复查缓存，核对临时页清理和焦点保持。单独记录联网、缓存、模拟与受阻的结果。
- 分页可能先变页码再换图片，必须同时核对图片编号和总数。仅在 BGG 明示 original 且所属游戏、图片编号、实际像素都一致时归档。
- 修改顶层源码后运行 `python3 scripts/package.py --sync-skill`。勿手改 Skill 下生成的 scripts 和 assets/chrome 或覆写用户的扩展注册。发布包只收代码、说明、测试、扩展和 Skill。
- 多助手复用同一份 bgg-research。Gemini CLI 同时读共享目录和专用目录，OpenCode 默认也读 Claude 目录。避免同源重复链接，用隔离 HOME 核对客户端发现结果。
- 对外发布只用 `npm run pack:public` 生成的归档。包根目录仅保留一个 `README.md`，否则 npm 可能选中其他语言。发布后核对 registry 的 `readmeFilename`、正文和未登录安装结果。发布旧维护版后也要复查包级 README，`latest` 未变时正文仍可能被清空。
