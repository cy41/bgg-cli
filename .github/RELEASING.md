# npm 发版

[发版工作流](workflows/publish.yml) 只对 `cy41/bgg-cli` 生效。普通提交不发包。GitHub Actions 里的 **Run workflow** 用于演练，只测试、打包和检查现有的公开安装。

1. 在 `main` 中统一 `package.json` 和 `chrome/manifest.json` 的稳定版本号，更新徽章、更新日志和相关示例。执行 `python3 -B scripts/package.py --sync-skill` 和 `npm test`，提交并推送。
2. 在要发布的提交上创建同名版本标签。下列命令会触发公开发布。

```sh
tag="v$(node -p "require('./package.json').version")"
git tag "$tag"
git push origin "refs/tags/$tag"
```

工作流检查标签指向的提交是否已存在于 `main`，在 macOS 上测试并构建公开包。发布任务只接收校验过的压缩包，通过 [npm 可信发布](https://docs.npmjs.com/trusted-publishers/) 获取短期身份，无需配置 `NPM_TOKEN`。可信发布方固定为 `cy41/bgg-cli` 和 `publish.yml`，更名时需先更新 npm 设置。

发布低于 npm 当前 `latest` 或主分支已有稳定版标签的维护版本时，工作流自动选择 `maintenance-主版本-次版本`（例如 `maintenance-1-4`），并分别验证指定版本安装和默认安装。

GitHub 仓库保持私有。为匹配发布身份，CI 构建的公开包在 `repository.url` 中注明仓库地址。私有仓库不生成来源证明。发布后检查 `latest`、包指纹、双语 README 和未登录安装。如果只有最后的安装检查失败，原工作流可直接重跑失败任务。验证代码更新后，在产物保留的 1 天内运行 `gh workflow run publish.yml -f verify_run=原发布任务数字编号`，会下载原包校验并匿名安装，不会触发发布。部分维护版的 npm 包级 README 字段为空，验证会检查版本记录和实际安装的 README。已发布的版本不能覆盖。
