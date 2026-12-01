# notices/ —— 随附产物索引

本目录放的是**收件人拿不到、但义务要求随附**的第三方许可文本。判据两条：

- **缺文本才补文本**：某个组件的许可全文在收件人拿到的东西里不存在 → 在本目录落一份逐字抄录的全文。
- **已有文本只给指针**：文本已经随仓库或随压缩包到达 → 不复制，只在这里指路。
- **npm 侧例外**：web 依赖树里**运行时闭包 + 全部直接依赖**的许可文本全量落进
  `notices/npm/`，不再依赖"收件人自行 `pnpm install` 就拿得到"这个假设（见下文 npm 节）。

所以本目录**不逐个列箱里的每一个 wheel**（数量以 `vendor/wheels/windows-x64/manifest.json` 的
`files[]` 为准）：每个 wheel 都自带至少一份许可
全文，且 `vendor/` 随仓库一起分发，收件人解包
就能看到——义务已满足。`THIRD_PARTY_NOTICES.md` 是**说明面**（讲清哪几条例外需要点名），本目录是
**产物面**（放放不进别处的文本）。

每份文本的**来源与读法**都记在下面这张表里，不按印象写。表里的版本号全部读自本仓实际分发的那个
二进制或那个 wheel，不读自"上游最新版"。

## 落文本（收件人拿不到）

| 文件 | 组件与版本 | 版本读自 | 文本取自 |
|---|---|---|---|
| `openssl/LICENSE.txt` | OpenSSL **3.5.5**（`libssl-3-x64.dll` / `libcrypto-3-x64.dll`，Apache-2.0） | 受管解释器 `ssl.OPENSSL_VERSION` = `OpenSSL 3.5.5 27 Jan 2026`；两个 DLL 的版本资源同为 `FileVersion=3.5.5`、`ProductName=The OpenSSL Toolkit` | 上游 tag `openssl-3.5.5` 的 `LICENSE.txt`（`raw.githubusercontent.com/openssl/openssl/openssl-3.5.5/LICENSE.txt`）；内容与 Apache 官方文本一致，尾部止于 `END OF TERMS AND CONDITIONS`。**该 tag 里没有 NOTICE 文件**（`LICENSE.txt` 是其根目录唯一一份许可类文本），所以 Apache-2.0 §4(d) 的 NOTICE 随附义务在 OpenSSL 这一项上**没有被触发** |
| `libffi/LICENSE` | `libffi-8.dll`（MIT） | 文件名里的 ABI 号 `8`；**该 DLL 没有版本资源**（`FileVersion` 为空），故不写具体 libffi 版本号 | 上游 `libffi/libffi` 主分支的 `LICENSE`（版权行 `Copyright (c) 1996-2026 Anthony Green, Red Hat, Inc and others.`） |
| `expat/COPYING.txt` | expat **2.7.4**（编进 `pyexpat.pyd`，MIT） | 受管解释器 `pyexpat.version_info` = `(2, 7, 4)` | 上游 tag `R_2_7_4` 的 `expat/COPYING`（版权行含 `Copyright (c) 2001-2025 Expat maintainers`） |
| `zlib/LICENSE.txt` | zlib **1.3.1**（编进解释器，zlib 许可） | 受管解释器 `zlib.ZLIB_VERSION` 与 `zlib.ZLIB_RUNTIME_VERSION` 均为 `1.3.1` | 上游 tag `v1.3.1` 的 `LICENSE`（`Copyright (C) 1995-2022 Jean-loup Gailly and Mark Adler`） |
| `tcl/license.terms` | Tcl **8.6.12**（`tcl86t.dll`，Tcl 自有 BSD 风格许可） | 该 DLL 版本资源 `FileVersion=8.6.12`、`ProductName=Tcl 8.6 for Windows` | 上游 tag `core-8-6-12` 的 `license.terms` |
| `sqlite/PUBLIC-DOMAIN.txt` | SQLite **3.50.4**（`sqlite3.dll` / `_sqlite3.pyd`，**公有领域**） | `sqlite3.sqlite_version` = `3.50.4`；DLL 版本资源 `FileVersion=3.50.4.0` | 逐字抄录 `https://sqlite.org/copyright.html` 中的**两句**声明，其余为本仓说明（产物自己就这么写；不是许可全文——它声明不需要许可） |
| `vcruntime/README.md` | `vcruntime140.dll` / `vcruntime140_1.dll` **14.44.35211.0**（微软**专有**再分发条款） | 两个 DLL 的版本资源 | **不放条款文字**，只立指针。这条判断由仓库所有者承担，形态就是"随仓库分发 + 不转述条款" |
| `klinecharts/LICENSE.txt` | KLineCharts **10.1.1**（Apache-2.0） | `apps/web/node_modules/klinecharts/package.json` 的 `version` 与 `license` 字段 | 从本仓实际安装的那份包目录逐字复制（`cp`，未改写） |
| `klinecharts/NOTICE.txt` | 同上，Apache-2.0 §4(d) 要求的 NOTICE | 同上 | 同上（含 `KLineChart / Copyright (c) 2019 lihu` 与 TradingView Lightweight Charts 的版权行） |
| `klinecharts/LICENSE-lightweight-charts.txt` | 随包的 TradingView Lightweight Charts 许可（Apache-2.0） | 包内 `licenses/LICENSE-lightweight-charts` | 同上 |
| `class-variance-authority/LICENSE.txt` | class-variance-authority **0.7.1**（Apache-2.0） | 包 `package.json` 的 `version` / `license` 字段 | 从本仓实际安装的包目录逐字复制。落文本的理由同 KLineCharts：`LICENSE` 住在 `node_modules/` 里，而该目录不随仓库分发，收件人拿不到。该包**不**带 NOTICE，所以 §4(d) 的随附义务在这里没有被触发 |

KLineCharts 与 class-variance-authority 那四行需要说清**为什么**要落文本：它们随 `node_modules/`
到达开发机，而 `node_modules/` 不随仓库分发，所以**收件人拿不到**——指向那个目录就等于
指向一条收件人打不开的路径。其余前端依赖依据的正是"收件人自行 `pnpm install` 就会拿到
各自的 `LICENSE` 文件"；这一层不再依赖该假设，运行时闭包与直接依赖全部
落进 `notices/npm/`，见下节。

## npm 侧落文本

范围 = **运行时闭包 ∪ 全部直接依赖**：从安装树 `node_modules/.pnpm/` 枚举出 702 个包
（去重后 name@version），运行时闭包 154 个（沿 `apps/web/package.json` 的 `dependencies` 边
遍历，打进 `dist/` 产物的那一族）加上直接依赖 34 个，去重 174；KLineCharts 与
class-variance-authority 已在顶层不重放，其余 172 个包中 171 个由脚本复制、
`react-remove-scroll-bar` 的文本从上游手工补拉；`notices/npm/` 现有 169 个包目录 / 170 份文本
（同名多版本共用一个目录），加上顶层两份共 171 个包目录 / 174 份文本。

每份文本**逐字复制自安装树里那个包自己的许可文件**，文件名照抄（`clsx` 的小写 `license`、
`tailwind-merge` 的 `LICENSE.md` 都不改名）。唯一例外：

| 文件 | 组件与版本 | 版本读自 | 文本取自 |
|---|---|---|---|
| `npm/react-remove-scroll-bar/LICENSE` | react-remove-scroll-bar **2.3.8**（MIT，运行时闭包内） | 该包 `package.json` 的 `version` / `license` 字段 | 上游仓库 `github.com/theKashey/react-remove-scroll-bar` 逐字取回——**包内没有任何许可文件**（根目录与 `dist/` 都没有嵌文本），568 包里唯一一个"字段说 MIT 而包内无文本"的运行时件；1,093 B，版权行 `Copyright (c) 2025 Anton Korzunov <thekashey@gmail.com>` |

`@fontsource-variable/geist`、`@fontsource-variable/geist-mono`、`@fontsource-variable/noto-sans-sc` 是 **OFL-1.1** 字体包。它们的 `LICENSE` 逐字复制到 `notices/npm/@fontsource-variable/<包名>/`；OFL-1.1 允许随软件分发，要求保留版权与许可文本、不得单独售卖字体，修改版不得使用保留字名（本仓未修改字体文件）。

dev 传递依赖（528 个）**不落文本**：它们是构建/测试工具链，不进 `dist/` 产物、不随任何
分发出仓；它们的 `license` 字段逐包记录在 [`npm/INVENTORY.md`](npm/INVENTORY.md)——由
`scripts/licenses/scan-npm-licenses.mjs` 从安装树生成、可重跑，702 行里没有 `license` 字段为空的包。

## 只给指针（文本已在收件人手上）

| 组件 | 文本在哪 |
|---|---|
| CPython 3.12.13 本体（PSF-2.0） | `vendor/python/windows-x64/tools/LICENSE.txt` |
| Tcl/Tk 中的 **Tk** 8.6.12 | `vendor/python/windows-x64/tools/tcl/tk8.6/license.terms`（另有 `tk8.6/demos/license.terms`） |
| `vendor/wheels/windows-x64/` 里的每个 wheel | 各 wheel 内的 `*.dist-info/*` 许可文件（`certifi`/`pathspec` 的 MPL-2.0 文本就在其中），随 `vendor/wheels/windows-x64/` 一起到达 |
| `pip-25.0.1` | `vendor/python/windows-x64/tools/Lib/ensurepip/_bundled/pip-25.0.1-py3-none-any.whl` 内 |
| `sqlite3.dll` / `_sqlite3.pyd` | 公有领域，见上表；不额外要求文本 |

`tools/` 整棵树里现存的许可文本只有上表第三列那三份（`LICENSE.txt` 与两份 `license.terms`）——
`Lib/` 下一份都没有。这就是"缺文本才补文本"那一半为什么会存在。

## 本目录不主张的事

不选许可证（根 `LICENSE` 是另一件事）、不声明任何组件"可以怎样用"、不替代法律意见。表里"文本取自"
那一列是给下一个核对的人可重跑的路径，不是许可结论的来源。
