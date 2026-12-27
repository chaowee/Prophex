# notices/ —— 随附产物索引

本目录放的是**收件人拿不到、但随分发必须提供的第三方许可文本与清单**。三类依赖各有机器生成的
清单，正文逐字取自实际安装的包或上游对应提交：

- Python wheel：`python/`，清单 `python/INVENTORY.md`
- npm 依赖：`npm/`，清单 `npm/INVENTORY.md`
- Rust 依赖：`rust/`，清单 `rust/INVENTORY.md`

`THIRD_PARTY_NOTICES.md` 是**说明面**（讲清边界、例外与分发形态），本目录是**产物面**。
`vendor/` 不入库；运行时包由 `scripts/runtime/runtime-bundle.json` 下载，便携包把解压后的
`app/python`、`app/web` 与本目录一起分发。

## Python wheel

`scripts/licenses/scan-python-licenses.mjs` 读取 `apps/gateway/requirements-lock.txt` 与
`vendor/wheels/windows-x64/` 的 wheel：

- 从 `*.dist-info/METADATA` 读取 `Name`、`Version`、`License-Expression`、`License`、
  `Classifier`；
- 把 wheel 内全部许可文件（`*.dist-info/licenses/` 及包内许可文件名匹配项）按原路径复制到
  `python/<规范化包名>/`，换行统一为 LF；
- 生成 `python/INVENTORY.md`。`--check` 校验每个文件的字节与清单是否漂移。

wheel 内没有许可文件的包会在生成阶段直接报错，不会静默跳过。

## Rust

`scripts/licenses/scan-rust-licenses.mjs` 通过
`cargo metadata --locked --filter-platform x86_64-pc-windows-msvc` 枚举依赖，读取每个 crate 的
Cargo.toml 许可声明与包根许可文件，复制到 `rust/<crate>-<version>/` 并生成 `rust/INVENTORY.md`
（含源码仓库列）。Cargo 包内不带许可文件的 5 个 crate 使用 `scripts/licenses/manual/rust/` 保存的
手工补拉文本：

| crate@版本 | 文本 | 来源 |
|---|---|---|
| `alloc-stdlib@0.3.0` | `LICENSE` | `https://github.com/dropbox/rust-alloc-no-stdlib` 提交 `0a81fd6928ea3b33c8cd484aa4575d50ffb98012` 的 `LICENSE`（BSD-3-Clause） |
| `selectors@0.41.0` | `LICENSE` | Mozilla 官方 MPL 2.0 正文 `https://www.mozilla.org/media/MPL/2.0/index.txt`；crate 声明 MPL-2.0，仓库 `servo/stylo` 该提交根目录无许可文件 |
| `webview2-com@0.39.1` | `LICENSE` | `https://github.com/wravery/webview2-rs` 提交 `edc2caf886175ccaebe86078c9cfe1ae2a187328` 的 `LICENSE`（MIT） |
| `webview2-com-macros@0.8.1` | `LICENSE` | `https://github.com/wravery/webview2-rs` 提交 `dffa41a8a46d3f5565eefbff2de57d38d399f158` 的 `LICENSE`（MIT） |
| `webview2-com-sys@0.39.1` | `LICENSE` | 同 `webview2-com@0.39.1` 提交的 `LICENSE`（MIT） |

MPL-2.0 的 Rust crate（`cssparser`、`cssparser-macros`、`dtoa-short`、`option-ext`、`selectors`）
未修改，许可文本与源码仓库见 `rust/INVENTORY.md` 与各自目录。

## npm

`scripts/licenses/scan-npm-licenses.mjs` 从安装树 `node_modules/.pnpm/` 枚举全部包，把**运行时闭包
∪ 全部直接依赖**的包内许可文件复制到 `npm/<包名>/`，并把全量 name@version 清单写入
`npm/INVENTORY.md`（含只在 dev 传递依赖里的包）。`package.json` 声明了 `license: MIT` 但包内没有
许可文件的 `react-remove-scroll-bar`，其文本由上游仓库逐字补拉；其余包内没有许可文件的选中包会
让 `--check` 失败。`KLineCharts` 与 `class-variance-authority` 的文本由顶层 `klinecharts/` 与
`class-variance-authority/` 承载，不重复复制。

## 其余落文本（原生库与手工索引）

| 文件 | 组件与版本 | 版本读自 | 文本取自 |
|---|---|---|---|
| `openssl/LICENSE.txt` | OpenSSL **3.5.5**（`libssl-3-x64.dll` / `libcrypto-3-x64.dll`，Apache-2.0） | 受管解释器 `ssl.OPENSSL_VERSION`；DLL 版本资源 | 上游 tag `openssl-3.5.5` 的 `LICENSE.txt`（该 tag 无 NOTICE，§4(d) 未触发） |
| `libffi/LICENSE` | `libffi-8.dll`（MIT） | 文件名 ABI 号 | 上游 `libffi/libffi` 的 `LICENSE` |
| `expat/COPYING.txt` | expat **2.7.4**（编入 `pyexpat.pyd`，MIT） | 受管解释器 `pyexpat.version_info` | 上游 tag `R_2_7_4` 的 `COPYING` |
| `zlib/LICENSE.txt` | zlib **1.3.1**（编入解释器，zlib 许可） | 受管解释器 `zlib.ZLIB_VERSION` | 上游 tag `v1.3.1` 的 `LICENSE` |
| `tcl/license.terms` | Tcl **8.6.12**（`tcl86t.dll`，Tcl BSD 风格许可） | DLL 版本资源 | 上游 tag `core-8-6-12` 的 `license.terms` |
| `sqlite/PUBLIC-DOMAIN.txt` | SQLite **3.50.4**（公有领域） | `sqlite3.sqlite_version` | `https://sqlite.org/copyright.html` 的两句声明与说明 |
| `vcruntime/README.md` | `vcruntime140.dll` / `vcruntime140_1.dll` **14.44.35211.0**（微软专有再分发条款） | DLL 版本资源 | 只立指针，不复制条款文字 |
| `klinecharts/` | KLineCharts **10.1.1**（Apache-2.0，含 NOTICE） | `apps/web/node_modules/klinecharts/package.json` | 从实际安装包目录逐字复制 |
| `class-variance-authority/LICENSE.txt` | class-variance-authority **0.7.1**（Apache-2.0，无 NOTICE） | 包 `package.json` | 从实际安装包目录逐字复制 |

## 只给指针（文本已在收件人手上）

| 组件 | 文本在哪 |
|---|---|
| CPython 3.12.13 本体（PSF-2.0） | 运行时树 `tools/LICENSE.txt`（便携包内 `app/python/LICENSE.txt`） |
| Tcl/Tk 中的 Tk 8.6.12 | 运行时树 `tools/tcl/tk8.6/license.terms` |
| `pip-25.0.1` | 运行时树内 `Lib/ensurepip/_bundled/pip-25.0.1-py3-none-any.whl` 内 |
| 各 Python wheel | 同时在各 wheel 内与 `notices/python/`（后者由脚本校验） |

## 本目录不主张的事

不选许可证（根 `LICENSE` 是另一件事）、不声明任何组件"可以怎样用"、不替代法律意见。逐包清单与
文本来源以 `python/INVENTORY.md`、`npm/INVENTORY.md`、`rust/INVENTORY.md` 为准。
