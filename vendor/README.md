# Vendored Runtime Artifacts

本目录是运行时 bundle 的落点，**内容不入库**；仓库只跟踪本说明文件。

- `python/windows-x64/tools`：固定版本 CPython（当前 3.12.13）
- `wheels/windows-x64`：与 `apps/gateway/requirements-lock.txt` 对应的离线 wheelhouse

## 获取

首次 `pnpm local:start`（或任意 `pnpm gateway:*` 命令）会自动下载并校验 bundle；也可以手动执行：

```powershell
pnpm runtime:fetch
```

下载地址、SHA256 与体积记录在 `scripts/runtime/runtime-bundle.json`。bundle 是 v0.1.0 Release 的附件；**不要删除仍被该清单引用的 Release 附件**。离线环境可先在有网机器上执行 `pnpm runtime:fetch`，再把整个 `vendor/` 目录复制过去。

## 完整性

`runtime:fetch` 先校验整个 zip 的 SHA256，再解压；`python/windows-x64/manifest.json` 与 `wheels/windows-x64/manifest.json` 分别记录运行时指纹与每个 wheel 的哈希，`pnpm local:start` 启动前会再次核对。

## 升级

1. 在干净检出上准备好新版本 `vendor/`；
2. 运行 `pnpm runtime:pack` 生成新 bundle（文件名带 wheelhouse 指纹），上传为新附件；
3. 更新 `scripts/runtime/runtime-bundle.json` 的 URL、SHA256、wheelhouse 指纹与体积；
4. 手工移走旧 `vendor/python` 与 `vendor/wheels`，再运行 `pnpm runtime:fetch` 验证。

每次内容变化都要用新的附件名，不要覆盖同名附件：GitHub CDN 可能继续返回旧内容，导致体积或 SHA256 校验失败。

`pnpm runtime:pack` 只负责打包，不会修改清单；上传与清单更新是发布步骤。
