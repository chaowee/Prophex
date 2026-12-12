# Third-party notices

> **这份文件说明什么**：本仓再分发第三方件时，需要**点名**的许可例外，以及那些例外要求随附的
> 产物落在哪里。**逐字的许可全文不在这里**——它们在 `notices/`（本仓放不进别处的文本）和各个
> wheel 自己带的文件里。
>
> **口径边界**：本仓**未使用 GPL / LGPL / AGPL / SSPL 系依赖**。但"宽松许可
> （MIT / BSD / Apache-2.0 / ISC）"这四个名字**盖不住全部**依赖：箱里有**弱著佐权**与**双许可**
> 例外，它们不在那四个里。逐条见下表。
>
> **不逐个列箱里的每一个 wheel**（数量以 `vendor/wheels/windows-x64/manifest.json` 的 `files[]` 为准）。
> 那里每个 wheel 都自带至少一份许可全文，
> 且 `vendor/` 入库随仓库一起到达收件人，义务已经满足；人工全量表在第二次改依赖时就会开始说谎。
> 只有下面两类需要点名：**不在"宽松许可"四个字里的例外**，以及**义务要求随附、而那份产物本身不在
> 仓库分发路径里**的项。

## 许可例外（Python wheel，按 METADATA 实读）

每格写的是**从哪个字段读到的**，不是推断。字段名照 `*.dist-info/METADATA` 的原样。

| 包（版本） | 许可 | 读自 |
|---|---|---|
| `certifi` 2026.11.20 | **MPL-2.0** | `License: MPL-2.0`，另有 classifier `License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)` |
| `pathspec` 1.1.1 | **MPL-2.0** | **只有** classifier `… (MPL 2.0)`——该 wheel 没有 `License` / `License-Expression` 字段 |
| `typing_extensions` 4.15.0 | **PSF-2.0** | `License-Expression: PSF-2.0` |
| `cryptography` 50.0.2 | **Apache-2.0 OR BSD-3-Clause** | `License: Apache-2.0 OR BSD-3-Clause`；wheel 内三份文本都在（`LICENSE`、`LICENSE.APACHE`、`LICENSE.BSD`） |
| `packaging` 26.2 | **Apache-2.0 OR BSD-2-Clause** | `License-Expression: Apache-2.0 OR BSD-2-Clause` |

`certifi` / `pathspec` 两份 MPL-2.0 都在箱里，随 `vendor/wheels/` 到达源码收件人（便携压缩包中则随预安装的
`app/python/Lib/site-packages/*.dist-info/` 到达收件人；`pathspec` 与 `packaging` 仅归属构建与开发工具链，不进入便携运行时）。

**MPL-2.0 是文件级弱著佐权**：不改动那些文件，
义务就只是"随附许可文本 + 指出它在哪"（这一条满足，见上表的 wheel 内文件）；一旦我们**改动**其中
某个文件，改动后的那个文件必须继续以 MPL-2.0 提供源码，并保留原有的 MPL 头。**这正是"宽松许可"
四个字盖不住它的原因**——宽松许可里没有"改了要还源码"这种条款。

顺带一条读表方法上的注意：`License` 字段是自由文本，不保证是 SPDX 表达式（部分 wheel 只提供 classifier 或只带 `License-Expression`）。
所以下面每一条都标了字段名。

还有一条同一类读法上的注意，因为它会被**搜出来**：拿箱内全部 wheel（计数以
`vendor/wheels/windows-x64/manifest.json` 的 `files[]` 为准，现为 36 个）的许可正文按词边界搜 GPL / LGPL / MPL
许可证名，有 6 个 wheel 命中，而除 `certifi` 与 `pathspec` 自身为 MPL-2.0（已在上表）外，其余命中处均是**条款背景措辞，不是这些包授给我们的那纸许可**——
MPL-2.0 正文第 1.12 节给 "Secondary License" 下的定义（`pathspec`、`setuptools` 的 `NOTICE`）、PSF/CNRI 那段"基于 Python 1.6.1 的
衍生作品若混入先前以 GPL 分发的不可分离材料则适用弗吉尼亚州法"（`librt`、`mypy`、
`typing_extensions`，这三个的 METADATA 均标明各自宽松或许可条款）。`setuptools`（`License-Expression: MIT`）
的许可文件里另附一份 vendored 组件说明。所以本文件说的"未使用 GPL / LGPL / AGPL / SSPL 系
依赖"，指的是**这些包据以授权给我们那份件所依据的条款**，不是"文本里搜不到那几个词"。

## vendored CPython 运行时（`vendor/python/windows-x64/tools/`）

这一棵树**整棵随仓库分发**，里面是别人编译的二进制，而它自带的许可文本只有三份：`LICENSE.txt`
（CPython 本体，PSF-2.0）与 `tcl/tk8.6/license.terms`、`tcl/tk8.6/demos/license.terms`。`Lib/` 下
一份都没有。树里缺的那些，文本在 `notices/`，**逐份的来源与读法记在 `notices/README.md` 的表里**：

| 树里的东西 | 许可 | 文本落点 |
|---|---|---|
| `libssl-3-x64.dll` / `libcrypto-3-x64.dll`（OpenSSL 3.5.5） | Apache-2.0 | `notices/openssl/LICENSE.txt` |
| `libffi-8.dll` | MIT | `notices/libffi/LICENSE` |
| `pyexpat.pyd` 内的 expat 2.7.4 | MIT | `notices/expat/COPYING.txt` |
| 解释器内的 zlib 1.3.1 | zlib 许可 | `notices/zlib/LICENSE.txt` |
| `tcl86t.dll`（Tcl 8.6.12） | Tcl 自有 BSD 风格许可 | `notices/tcl/license.terms`（**Tk** 那份在树里已有，见上） |
| `sqlite3.dll` / `_sqlite3.pyd`（3.50.4） | **公有领域**，不需要许可 | `notices/sqlite/PUBLIC-DOMAIN.txt` |
| `vcruntime140.dll` / `vcruntime140_1.dll`（14.44.35211.0） | **微软专有**再分发条款，不是开源许可 | `notices/vcruntime/README.md`（指针；条款文字不在本仓复制） |
| `Lib/ensurepip/_bundled/pip-25.0.1-py3-none-any.whl` | MIT | 读自那个 wheel 内 `pip-25.0.1.dist-info/METADATA` 的 `License: MIT` 与 `Classifier: License :: OSI Approved :: MIT License`；全文 `pip-25.0.1.dist-info/LICENSE.txt`（1,093 B，版权行写 "Copyright (c) 2008-present The pip developers"），随树到达、无需另补 |

关于 OpenSSL 需要写准一句：**它没有 NOTICE 文件**——上游 tag `openssl-3.5.5` 的根目录里只有
`LICENSE.txt`。Apache-2.0 §4(d) 只在被分发的那份件**带** NOTICE 时才要求随附，所以这条义务在
OpenSSL 上没有被触发；需要随附的是 `LICENSE.txt` 本身，而树里没有它，义务靠
`notices/openssl/LICENSE.txt` 这一份满足。

## KLineCharts 10.1.1

Prophex 的行情画布用 KLineCharts。它是 **Apache-2.0**，并且**带 NOTICE**，所以 §4(d) 的随附义务
在这里是**被触发**的：本仓把该包的 `LICENSE.txt`、`NOTICE.txt` 以及随包的 `LICENSE-lightweight-charts.txt`
三份**逐字复制**到 `notices/klinecharts/`。NOTICE 里有两条版权行（`KLineChart / Copyright (c) 2019 lihu`
与 TradingView Lightweight Charts 的版权行）。

这些文本不能只指望住在 `apps/web/node_modules/klinecharts/`：`node_modules/` 不随仓库分发，
收件人拿不到那个路径，而 `apps/web/package.json` 的依赖是他们自己
`pnpm install` 出来的——那个目录不是分发面。需要随附的产物在 `notices/klinecharts/`，它随仓库到达。

Source: https://github.com/liihuu/KLineChart

## class-variance-authority 0.7.1

前端用到的另一个 **Apache-2.0** 依赖。它**不**带 NOTICE（§4(d) 未触发），但它的 `LICENSE` 同样住在
`node_modules/` 里，所以复制一份到 `notices/class-variance-authority/LICENSE.txt`。

## npm 依赖（apps/web）：运行时闭包 + 直接依赖，全量落文本

web 侧组件树由 `apps/web/package.json` 声明、pnpm 安装到根 `node_modules/.pnpm/`。 起
`notices/` 的"缺文本才补文本"口径对 npm 这一侧收窄为**全量落文本**：从安装树枚举出
**702 个**包（去重后 name@version），把**运行时闭包**（从 14 个 runtime 依赖沿 `dependencies`
边遍历，**154 个**——打进 `dist/` 产物的那一族）与**全部直接依赖**（34 个）的包内许可文件逐字
复制到 `notices/npm/<包名>/`。两集合去重后 174 个，KLineCharts 与 class-variance-authority 的
文本已在顶层（上文两节），不再复制第二份；其余 172 个包中 171 个由脚本复制、
`react-remove-scroll-bar` 的文本从上游手工补拉。`notices/npm/` 现有 **169 个包目录 / 170 份文本**
（同名多版本共用一个目录），加上顶层两份共 **171 个包目录 / 174 份文本**（`tailwind-merge` 的
`LICENSE.md`、`clsx` 的小写 `license` 都照抄原名）。
全量逐包清单（含没落文本的）在 `notices/npm/INVENTORY.md`，由 `scripts/licenses/scan-npm-licenses.mjs`
生成、可重跑——依赖变更后重跑它，并同步本节与 `notices/README.md` 的数字。

**`react-remove-scroll-bar@2.3.8` 要单独点名**：它在运行时闭包里（`@radix-ui/react-select` 经
`react-remove-scroll` 用到），但**包内没有任何许可文件**（根目录与 `dist/` 都没有嵌文本），
`package.json` 只有一个 `license: MIT` 字段。它的 MIT 全文是从上游仓库
`github.com/theKashey/react-remove-scroll-bar` 逐字取回的，落在
`notices/npm/react-remove-scroll-bar/LICENSE`（1,093 B，版权行
`Copyright (c) 2025 Anton Korzunov <thekashey@gmail.com>`）。这是 702 个包里唯一一个
"字段说 MIT 而包内无文本"的运行时件。

**dev 传递依赖（528 个）只进清单、不落文本**：它们是构建/测试工具链（eslint、vitest、
typescript 这一族），不进 `dist/` 产物、不随任何分发出仓，义务面到不了它们；它们的 `license`
字段逐包记录在 `INVENTORY.md` 里。字段分布（逐行实读，非推断）：MIT 623、Apache-2.0 27、
ISC 24、BSD-2-Clause 9、BSD-3-Clause 4、OFL-1.1 3、BlueOak-1.0.0 3、MPL-2.0 2、
CC-BY-4.0 2、0BSD 2、MIT-0 / Python-2.0 / CC0-1.0 各 1。与"宽松许可四个名字"口径有关的三个点名：

- **`axe-core`（4.12.1 与 4.14.1 两个版本）是 npm 侧仅有的 MPL-2.0**（另有 2 个含 "MPL" 字样的 grep 命中是
 `te**MPL**ate` 的子串误报，license 字段都是 MIT）。它在 dev 工具链里、不在运行时闭包里；
 口径 dev 传递依赖不落文本，包内自带的 `LICENSE` 与 `LICENSE-3RD-PARTY.txt` 以
 `INVENTORY.md` 的逐包记录为准。
- **`minimatch` 10.2.5 / 11.0.10 的 BlueOak-1.0.0** 不是四名字里的任何一个（OSI 认可、带专利报复条款），
 同样只在 dev 工具链里；同样 口径只进 `INVENTORY.md`。
- **`@fontsource-variable/geist@5.3.0`、`@fontsource-variable/geist-mono@5.3.0`、
 `@fontsource-variable/noto-sans-sc@5.3.1` 是 npm 侧的 OFL-1.1 字体**，在运行时闭包里、
 随 `dist/` 产物到达收件人；许可文本逐字复制在
 `notices/npm/@fontsource-variable/<包名>/LICENSE`。OFL-1.1 允许随软件分发，要求保留版权
 与许可文本、不得单独售卖字体，修改版不得使用保留字名（本仓未修改字体文件）。

`license` 字段是自由文本、不保证完整——这与 wheel 那节同一条读法注意。运行时闭包 154 个的
字段落在 MIT / ISC / Apache-2.0 / 0BSD / OFL-1.1 之内，没有一条 software copyleft（OFL-1.1
是字体专用许可，不是软件 copyleft）。

## websockets 16.1.1

Gateway 的出站行情流客户端用它。METADATA 的 `License-Expression` 字段为 **BSD-3-Clause**，许可全文
在 wheel 内（`websockets-16.1.1-…whl` 的 `*.dist-info/LICENSE`），随 `vendor/wheels/` 到达。

Source: https://github.com/python-websockets/websockets

## 桌面便携壳（`apps/desktop/src-tauri/`，Tauri v2 / Rust）

Windows 便携版可执行文件 `Prophex.exe` 基于 Tauri v2 与 Rust 构建，调用系统自带 Microsoft Edge WebView2 运行时，不捆绑 Chromium。直接声明的 Rust 依赖均采用 MIT 或 Apache-2.0 双许可：

- `tauri` 2 / `tauri-build` 2 / `tauri-plugin-single-instance` 2 / `tauri-winrt-notification` 0.7（Apache-2.0 OR MIT）
- `tokio` 1 / `tokio-tungstenite` 0.26 / `futures-util` 0.3 / `reqwest` 0.12 / `serde` 1 / `serde_json` 1 / `url` 2 / `webview2-com` 0.39 / `windows-core` 0.62 / `windows-sys` 0.59（MIT 或 Apache-2.0 OR MIT）

## TA-Lib（`ta_lib` 0.8.0）——没有进箱，但缺口读清楚了

**结论先说：不进箱**。
本节留的是**支撑那个决定的实测事实**——将来若重新评估，不必再解一次箱。实测对象是从 PyPI 按
`--only-binary=:all:` 取来的 `ta_lib-0.8.0-cp312-cp312-win_amd64.whl`（1,154,020 B / 21 个条目，
sha256 `4a4416724970d4bc6a99c27b277f2752e46d63105fe2135661594ae559fa63be`）；**解到仓库外的临时目录，
不 `pip install`、不落 `vendor/`**，命令见下面「怎么重跑这份清点」。

| 事实 | 读到的东西 | 读自哪里 |
|---|---|---|
| 许可证**没有机器可读依据** | `METADATA` 只有 `License-File: LICENSE` 与 `Dynamic: license-file`；**没有** `License:`、**没有** `License-Expression:`，19 条 `Classifier` 里**没有任何** `License ::` 条目。"BSD 2-Clause" 只以一张 shields 徽章图片出长描述里 | wheel 内 `ta_lib-0.8.0.dist-info/METADATA` |
| 捆绑的 C 库**没有许可全文** | wheel 内唯一与许可有关的条目是 `ta_lib-0.8.0.dist-info/licenses/LICENSE`（1,291 B）：那是**包装层**自己的 BSD-2-Clause 全文，而且**整份没有版权行**（两条条件都写着 "the above copyright notice"，上面却没有那份声明） | 同上那份正文 + wheel 清单 |
| **不带** `NOTICE` | 21 个条目里没有 `NOTICE`，也没有 `AUTHORS` / `COPYRIGHT` / `COPYING`。唯一写明了权利人的 "Copyright" 是 `talib/_abstract.pxi` 的一条源码注释（不是许可文件、没有对应正文）；那份 `LICENSE` 里 "copyright" 出现 4 次，全是 BSD 模板的泛称措辞 | wheel 清单 + 逐条目 grep |
| C 库**静态进二进制**，运行时不需要外部 TA-Lib | 唯一二进制是 `talib/_ta_lib.cp312-win_amd64.pyd`（1,857,024 B）；没有 `.dll`、没有 `.libs/`、没有 vendored C 源码目录。那个 `.pyd` 里的 `TA_*` 明文符号数为 **0**，引用到的 `.dll` 只有 `python312.dll` / `KERNEL32.dll` / `VCRUNTIME140.dll` / `api-ms-win-crt-{heap,math,runtime,string}`——两边都没有 TA-Lib，说明 C 函数是编译进去的。与上游自述一致（0.6.5 起的二进制轮子 "include the underlying TA-Lib C library"） | wheel 内那个 `.pyd` + `METADATA` 长描述 |
| 那份 C 库自己是什么许可 | **BSD-3-Clause**，版权行 `Copyright (c) 1999-2026, Mario Fortier`；其仓库根目录**也没有** `NOTICE` | ⚠️ **上游仓库 `ta-lib/ta-lib`（网络读取），不在 wheel 内**—— 这一条**不构成进箱依据**，它只说明"要补的那份文本是哪一份" |

合起来的后果：wheel 里那份 BSD-2 全文**盖不住**被静态链进 `.pyd` 的那份 C 库，差的正是第三款
（广告/署名条款）与那份署名。所以"若将来进箱要补什么"有确定答案：把 C 库的 BSD-3 全文（含
`Copyright (c) 1999-2026, Mario Fortier`）落到 `notices/`，而不是只复制 wheel 里那份缺版权行的文本。
另有一条与许可无关、但同样改变进箱代价的事实：它的 `Requires-Dist: numpy` **不带版本钉**，真要进箱还会额外引入整套 `numpy` 二进制轮子与一次独立的版本钉死决定。

## 怎么重跑这份清点

上面每一格都不是印象，是跑出来的。这些命令只读，产物一律不落进仓库：

```bash
# 箱内全部 wheel（现 36 个）的许可字段、许可全文文件数、是否带 NOTICE
python - <<'EOF'
import glob, zipfile, re, os
for p in sorted(glob.glob("vendor/wheels/windows-x64/*.whl")):
 with zipfile.ZipFile(p) as z:
 m = next(n for n in z.namelist if n.endswith("METADATA"))
 t = z.read(m).decode("utf-8", "replace")
 lic = re.findall(r"^License(?:-Expression)?: (.+)$|^Classifier: License :: (.+)$", t, re.M)
 files = [n for n in z.namelist if re.search(r"(LICENSE|COPYING|NOTICE|AUTHORS)", n, re.I)]
 print(os.path.basename(p), ["|".join(x) for x in lic], len(files),
 "NOTICE" if any(n.endswith("NOTICE") for n in files) else "")
EOF

# vendored 树里到底有哪些许可文本；DLL 清单
find vendor/python/windows-x64/tools \( -iname "*license*" -o -iname "NOTICE*" -o -iname "*copying*" \)
ls vendor/python/windows-x64/tools/DLLs | grep -iE "ssl|crypto|ffi|sqlite|tcl|tk"

# npm 侧：全量清单（notices/npm/INVENTORY.md）+ 落文本（运行时闭包 + 直接依赖）
node scripts/licenses/scan-npm-licenses.mjs

# 受管解释器自报的三方组件版本（notices/ 表里那几个版本号的唯一来源）
vendor/python/windows-x64/tools/python.exe -c "import ssl, sqlite3, zlib, pyexpat; print(ssl.OPENSSL_VERSION, sqlite3.sqlite_version, zlib.ZLIB_VERSION, pyexpat.version_info)"

# 前端：版本、license 字段、包内文本（开发机上有、收件人拿不到，所以文本已复制进 notices/）
ls apps/web/node_modules/klinecharts && cat apps/web/node_modules/klinecharts/NOTICE

# notices/ 每份文本非空，且上游原件与复制件逐字节相同
find notices -type f -empty # 应为空
cmp apps/web/node_modules/klinecharts/NOTICE notices/klinecharts/NOTICE.txt

# 清单里有没有许可字段；脚本里有没有许可逻辑
node -e "console.log(Object.keys(require('./vendor/wheels/windows-x64/manifest.json')))"
grep -ril licen scripts/ | wc -l
```

**"全仓依赖均为宽松许可"这类说法的判据**：`grep -n "宽松许可" THIRD_PARTY_NOTICES.md` 的命中**只该**
出「口径边界」那一段与 MPL 那一段里（本条判据自己那一行除外），且逐处都在**否定**它。
哪天出现一行在平铺直叙地主张它，就是这条修正被改回去了。

## 本文件不主张的事

不承载项目自身的许可全文；不声明任何组件
"可以怎样用"；不是法律意见；也不是**逐份**的全量清单——箱内每个 wheel 都自带至少一份许可全文，
全量清单就是 `vendor/wheels/windows-x64/manifest.json` 的 `files[]`，这里只点名需要单独说明的例外。
