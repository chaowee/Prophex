# 参与贡献

感谢你愿意改进 Prophex。提交 Issue 或 PR 前，请先阅读本文件；代码规约（模块边界、代码洁癖、文档规则）统一见 [`AGENTS.md`](AGENTS.md)，本文件只负责贡献流程。

## 环境

- Windows 10/11 x64
- Node.js 22.12+
- pnpm 10（Node.js 自带 Corepack，可执行 `corepack enable`）
- Rust 稳定工具链（`cargo`，用于依赖一致性校验与桌面壳构建）
- 首次开发先执行 `pnpm install`

## 本地开发

```powershell
pnpm gateway:dev         # 终端 1：启动本地网关（18432）
pnpm dev                 # 终端 2：启动前端开发服务器（5174）
pnpm check               # 完整 15 段质量门禁（同时构建前端并准备受管运行时）
pnpm desktop:smoke       # 隔离验证便携版运行时与已构建前端产物启动
```

首次运行 `pnpm gateway:dev` 会自动下载并校验受管 Python 运行时 bundle（约 57 MB，只需一次）；也可以先执行 `pnpm runtime:fetch`。桌面壳（`apps/desktop/src-tauri/`）在 GitHub Actions `windows-latest` 上编译校验与打包。

## 提交前

- 改动所在域的相关测试必须通过。
- 涉及前后端契约、模块边界、预算或依赖方向的改动，跑完整的 `pnpm check`。
- 不提交 `.runtime/`、`vendor/` 下的运行时内容、密钥、个人数据或与本仓库无关的大文件。

## Issue

- 先搜索是否已有相同问题。
- Bug 请附 Windows 版本、Prophex 版本、复现步骤、期望与实际结果；日志请先移除密钥与个人数据。
- 使用问题与开放式讨论请走 [Discussions](https://github.com/chaowee/Prophex/discussions)。
- 安全漏洞不要开公开 Issue，按 [`SECURITY.md`](SECURITY.md) 私下报告。

## Pull Request

- 一个 PR 只做一件事；说明「改了什么、为什么」。
- UI 改动请附截图或短录屏。
- 在 PR 描述中列出跑过的测试命令。
- 使用 AI 辅助编写代码时，请披露，并确认你理解、复核过生成的代码。
- 合并方式为 Squash；合并后临时分支会自动删除。

## 语言

Issue、PR 和讨论可以使用中文或英文。

## 行为准则

参与本项目即表示同意遵守 [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)。
