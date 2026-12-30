# 发布 YILoader v0.1.0-rc.1

这是一次**导入实测镜像**的预发布，不从当前分支重新编译。对应 YILink 0.1.0、协议 1。Actions 不拉取 SDK、Labs，也不接触设备。摘要用于确认文件与审核过的样本相同，不是构建可复现性证明或数字签名。

## 维护者操作

1. 确认 GitHub 默认分支 `main` 已包含[工作流](../.github/workflows/release.yml)、[版本清单](../releases/rc1.json)及下方源提交。允许 Actions 令牌写入仓库内容及创建该标签。标签和同名 Release 应尚不存在。运行工作流的提交与标签指向的源提交可以不同。
2. 使用已登录且有写权限的 GitHub CLI，在 YILoader 仓库根目录执行下列 PowerShell。`$bin` 指向保留的实测镜像，按需调整目录，保留文件名。**只创建草稿，不预建标签，不手动点发布。**

```powershell
$tag = 'v0.1.0-rc.1'
$source = '9962de3c13d3a6034713c0c969aaad515775488a'
$bin = 'out/arm-sd/platform/hosted_f2/M1PLUS.BIN'
$sha = '29ba67e16017d42bee855695ae27b6341f47589190f5d442160ed317e77bb275'
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $bin -ErrorAction Stop).Hash -ne $sha) { throw 'Wrong RC1 image' }
gh release create $tag $bin --target $source --draft --prerelease --title "YILoader $tag" --notes "3.2-f2 SD Loader RC1 / YILink 0.1.0 / protocol 1. Source: $source. M1PLUS.BIN SHA-256: $sha."
if ($LASTEXITCODE) { throw 'Check draft creation' }
```

3. 在 GitHub 检查草稿说明和唯一附件 `M1PLUS.BIN`。确认后，在 Actions → **Publish YILoader RC1** → **Run workflow** 选择 `main`，或执行 `gh workflow run release.yml --ref main`。这一步会真的发布；命令返回仅表示已请求运行。运行期间不要编辑草稿或创建标签。
4. 检查 Actions 日志及以下结果：`isDraft=false`、`isPrerelease=true`，提交与上方完整 SHA 一致，附件恰为 `M1PLUS.BIN`、`rc1.json`、`SHA256SUMS`。清单取自本次工作流提交，校验文件记录镜像摘要。

```powershell
gh release view v0.1.0-rc.1 --json isDraft,isPrerelease,assets,url
gh api 'repos/{owner}/{repo}/commits/v0.1.0-rc.1' --jq .sha
```

## 中断与复核

若运行失败，先查看草稿、标签和附件。仍是指定源提交的草稿且标签尚未创建时，可修正输入后再次手动运行；已上传的清单与校验文件必须逐字节一致，工作流不会覆盖附件。若已发布或标签已存在，先人工核查，不自动重发或移动标签。

下载发布附件至同一空目录后，可在 Linux 运行 `sha256sum -c SHA256SUMS`，或在 PowerShell 运行 `Get-FileHash -Algorithm SHA256 .\M1PLUS.BIN` 与上述固定摘要对照。适用环境和配套样本限制见 [SD Loader](SD_LOADER.md)。
