# Third-party notices

> **这份文件说明什么**：本仓再分发第三方件时的许可边界、需要单独点名的例外，以及许可全文在哪里。
> 逐字的许可全文不写在这里：它们在 `notices/` 下，由脚本从实际安装的包或上游对应提交生成/复制。
>
> **分发形态**：`vendor/` 不入库（只保留 `vendor/README.md`）。开发与 CI 通过 `pnpm runtime:fetch`
> 按 `scripts/runtime/runtime-bundle.json` 下载运行时包；便携版把解压后的 `app/python`、前端产物和
> `notices/` 一起放进压缩包。为避免把许可义务押在"收件人自行安装依赖"上，Python wheel、npm 运行时
> 闭包、Rust Cargo 依赖的许可文本都已落到 `notices/`，并由脚本校验零漂移。
>
> **逐包清单**（由脚本产出，不手写数字）：
> - Python：`notices/python/INVENTORY.md`
> - npm：`notices/npm/INVENTORY.md`
> - Rust：`notices/rust/INVENTORY.md`
>
> **许可边界**：生产运行时没有 GPL / AGPL / SSPL 系依赖；但存在弱著佐权与构建期例外：
> `certifi`（运行时）与 `pathspec`（构建工具）为 MPL-2.0；桌面包依赖的 5 个 Rust crate
> （`cssparser`、`cssparser-macros`、`dtoa-short`、`option-ext`、`selectors`）为 MPL-2.0；
> `setuptools` 内 vendored 的 `autocommand 2.2.2` 为 LGPLv3，只属于构建工具链，不进入便携运行时。
> 其余逐项以各清单里的 METADATA / Cargo.toml 字段为准。

## Python wheel 依赖

`apps/gateway/requirements-lock.txt` 钉死版本与 sha256；`scripts/licenses/scan-python-licenses.mjs`
从 `vendor/wheels/windows-x64/` 的每个 wheel 读取 `*.dist-info/METADATA` 与全部许可文件，按 wheel 内
原路径逐字复制到 `notices/python/<包名>/`，并生成 `notices/python/INVENTORY.md`。`--check` 在 CI 中
校验文本与清单零漂移。

需要单独点名的例外（版本以 `notices/python/INVENTORY.md` 为准）：

| 包 | 许可 | 说明 |
|---|---|---|
| `certifi` | **MPL-2.0** | 生产运行时依赖；许可全文在 `notices/python/certifi/` |
| `pathspec` | **MPL-2.0** | 仅构建/开发工具链，不进入便携运行时 |
| `cryptography` | **Apache-2.0 OR BSD-3-Clause** | 三份文本（LICENSE / LICENSE.APACHE / LICENSE.BSD）都在 `notices/python/cryptography/` |
| `packaging` | **Apache-2.0 OR BSD-2-Clause** | 构建/开发工具链 |
| `typing-extensions` | **PSF-2.0** | 运行时依赖（FastAPI/Pydantic 链路） |
| `setuptools` | MIT（包自身） | wheel 内 vendored `autocommand 2.2.2` 为 **LGPLv3**，文本在 `notices/python/setuptools/`；仅构建工具链 |

MPL-2.0 是文件级弱著佐权：未修改这些文件时，义务是随附许可文本并保留原有声明；若修改了其中
某个文件，修改后的文件须继续以 MPL-2.0 提供源码。仓库未改动这些文件，许可文本与来源路径随
`notices/python/` 分发。

`License` 字段是自由文本，不保证是 SPDX 表达式；`notices/python/INVENTORY.md` 同时记录
`License-Expression`、`License` 与 `Classifier` 的原始内容，逐包以该清单为准。许可正文里出现
GPL/LGPL/MPL 字样并不等于该包以此授权（可能是条款背景或 vendored 组件），判断依据是 METADATA
字段与清单里的来源记录。

## vendored CPython 运行时与原生库（`vendor/python/windows-x64/tools/`）

这棵树随运行时包下载，并随便携压缩包进入 `app/python`；仓库本身只跟踪 `vendor/README.md`。它自带
的许可文本有 `LICENSE.txt`（CPython 本体，PSF-2.0）与 `tcl/tk8.6/license.terms` 等，缺失的原生库
文本在 `notices/` 下：

| 树里的东西 | 许可 | 文本落点 |
|---|---|---|
| `libssl-3-x64.dll` / `libcrypto-3-x64.dll`（OpenSSL 3.5.5） | Apache-2.0 | `notices/openssl/LICENSE.txt` |
| `libffi-8.dll` | MIT | `notices/libffi/LICENSE` |
| `pyexpat.pyd` 内的 expat 2.7.4 | MIT | `notices/expat/COPYING.txt` |
| 解释器内的 zlib 1.3.1 | zlib 许可 | `notices/zlib/LICENSE.txt` |
| `tcl86t.dll`（Tcl 8.6.12） | Tcl 自有 BSD 风格许可 | `notices/tcl/license.terms`（**Tk** 那份在树里已有） |
| `sqlite3.dll` / `_sqlite3.pyd`（3.50.4） | **公有领域** | `notices/sqlite/PUBLIC-DOMAIN.txt` |
| `vcruntime140.dll` / `vcruntime140_1.dll`（14.44.35211.0） | **微软专有**再分发条款 | `notices/vcruntime/README.md`（指针） |
| `Lib/ensurepip/_bundled/pip-25.0.1-py3-none-any.whl` | MIT | 那个 wheel 内 `pip-25.0.1.dist-info/LICENSE.txt`，随树到达 |

OpenSSL 上游 tag `openssl-3.5.5` 没有 NOTICE 文件，因此 Apache-2.0 §4(d) 的 NOTICE 随附义务未被
触发；需要随附的是 `LICENSE.txt` 本身，已落在 `notices/openssl/`。

## KLineCharts 10.1.1 与 class-variance-authority 0.7.1

`KLineCharts` 是 Apache-2.0 且带 NOTICE：`LICENSE.txt`、`NOTICE.txt`、
`LICENSE-lightweight-charts.txt` 逐字复制在 `notices/klinecharts/`。
`class-variance-authority` 是 Apache-2.0、不带 NOTICE，其 `LICENSE.txt` 在
`notices/class-variance-authority/`。两者的 `node_modules/` 路径不随仓库或便携包分发，所以文本必须
在 `notices/` 里。

## npm 依赖（`apps/web`）

`scripts/licenses/scan-npm-licenses.mjs` 从安装树 `node_modules/.pnpm/` 枚举全部包，把**运行时闭包
与全部直接依赖**的包内许可文件逐字复制到 `notices/npm/`，全量列表（含只进清单的 dev 传递依赖）写到
`notices/npm/INVENTORY.md`。dev 传递依赖不进 `dist/`、也不随分发出仓，因此只记录 `license` 字段、
不复制文本；运行时闭包和直接依赖都必须有文本，`--check` 会拒绝缺失或漂移。

需要点名的项：

- `@fontsource-variable/geist`、`@fontsource-variable/geist-mono`、
  `@fontsource-variable/noto-sans-sc` 是 **OFL-1.1** 字体，许可文本在
  `notices/npm/@fontsource-variable/<包名>/LICENSE`。OFL-1.1 允许随软件分发，要求保留版权与许可
  文本、不得单独售卖字体、修改版不得使用保留字名；本仓未修改字体文件。
- `axe-core` 是 dev 工具链里的 **MPL-2.0**，`minimatch` 11.x 是 dev 工具链里的
  **BlueOak-1.0.0**；两者只进 `notices/npm/INVENTORY.md`，不进入 `dist/`。
- `react-remove-scroll-bar` 在运行时闭包里但包内没有许可文件（`package.json` 只写 `MIT`）；MIT 全文
  从上游仓库逐字取回，放在 `notices/npm/react-remove-scroll-bar/LICENSE`。这是 `notices/npm/` 里唯一
  手工补拉的运行时文本。

## websockets 17.4

Gateway 出站行情流客户端使用 `websockets`。其 `License-Expression` 为 **BSD-3-Clause**，许可全文
既在 wheel 内，也随 `notices/python/websockets/` 分发。

## 桌面便携壳（`apps/desktop/src-tauri/`，Tauri v2 / Rust）

`Cargo.lock` 已入库；`scripts/licenses/scan-rust-licenses.mjs` 通过 `cargo metadata --locked
--filter-platform x86_64-pc-windows-msvc` 枚举全部 Rust 依赖（含传递依赖），把每个 crate 的许可
文件逐字复制到 `notices/rust/<crate>-<version>/`，并生成 `notices/rust/INVENTORY.md`（含许可声明与
源码仓库）。没有随包许可文件的 5 个 crate（`alloc-stdlib`、`selectors`、`webview2-com`、
`webview2-com-macros`、`webview2-com-sys`）使用 `scripts/licenses/manual/rust/` 中保存的上游对应
提交或标准 MPL-2.0 正文，清单的"文本来源"列会标明。

- 直接声明：`tauri`、`tauri-build`、`tauri-plugin-single-instance`、`tauri-winrt-notification` 为
  Apache-2.0 OR MIT；`tokio`、`tokio-tungstenite`、`futures-util`、`reqwest`、`serde`、`serde_json`、
  `url`、`webview2-com`、`windows-core`、`windows-sys` 为 MIT 或 Apache-2.0 OR MIT。
- **MPL-2.0** 传递依赖：`cssparser`、`cssparser-macros`、`dtoa-short`、`option-ext`、`selectors`。
  这些 crate 未修改；许可全文与源码仓库（含精确版本）在 `notices/rust/` 与
  `notices/rust/INVENTORY.md`，随 `Prophex.exe` 一并提供。
- 便携壳调用系统自带 Microsoft Edge WebView2 运行时，不捆绑 Chromium。

## 怎么重跑这些清点

```bash
# Python wheel：从 vendor/wheels 提取许可文本与清单
node scripts/licenses/scan-python-licenses.mjs
node scripts/licenses/scan-python-licenses.mjs --check

# Rust：从 Cargo.lock / Cargo registry 提取许可文本与清单
node scripts/licenses/scan-rust-licenses.mjs
node scripts/licenses/scan-rust-licenses.mjs --check

# npm：从安装树提取运行时闭包与直接依赖的许可文本与清单
node scripts/licenses/scan-npm-licenses.mjs
node scripts/licenses/scan-npm-licenses.mjs --check
```

## 本文件不主张的事

不承载项目自身的许可全文（见根 `LICENSE`）；不声明任何组件"可以怎样用"；不是法律意见；也不
替代逐包清单。全量清单在 `notices/{python,npm,rust}/INVENTORY.md`，这里只解释边界与需要单独点名
的项。
