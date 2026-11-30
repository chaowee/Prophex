vcruntime140.dll / vcruntime140_1.dll（微软专有再分发条款）

本目录**不放**许可全文，也**不放**任何转述的条款文字——这两份 DLL 不是开源组件，它们的再分发
条件由微软的专有许可条款规定，而那份条款本身受版权保护、且会随版本改动。这里只立一个指针，
把"仓里有这两份二进制"这件事写清楚。

本仓分发的文件与其版本资源（读自 `Get-Item … .VersionInfo`，逐字抄录；字段里的 `?` 是
`©`/`®` 在控制台编码下丢失的位置）：

 vendor/python/windows-x64/tools/vcruntime140.dll
 FileVersion=14.44.35211.0 ProductName=Microsoft® Visual Studio®
 LegalCopyright=© Microsoft Corporation. All rights reserved.

 vendor/python/windows-x64/tools/vcruntime140_1.dll
 FileVersion=14.44.35211.0 ProductName=Microsoft® Visual Studio®
 LegalCopyright=© Microsoft Corporation. All rights reserved.

它们不是本仓直接引入的依赖，而是受管 CPython 运行时（`vendor/python/windows-x64/tools/`）自带的
组件；`python312.dll` 需要它们才能加载。

条款与"能否随自己的产品再分发"的权威出处（下列链接均可打开）：

- 微软软件许可条款（VC++ 再分发运行时）：`https://aka.ms/VCRedistLicense`
 （解析到 `https://visualstudio.microsoft.com/license-terms/vs2026-ga-visualcpp-v14-redist-runtime/`）
- 可再分发文件清单与说明：`https://learn.microsoft.com/en-us/cpp/build/redistributing-visual-cpp-files?view=msvc-170`
- 当前受支持的运行时版本：`https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist?view=msvc-170`

**这条判断由仓库所有者承担，本节记录的是它的形态，不是一处待决。**
"把微软专有二进制随仓库逐份分发"是否落在微软专有再分发条款允许的形态之内——那份条款本身受版权
保护、且会随版本改动，无法靠脚本或本目录判定，所以这里的形态是**不放条款文字、只立指针**。
另一种备选形态（不改变义务，只改变"谁在分发、以什么形态"）是把整棵 vendored 运行时与 wheel 箱
移到发布产物附件里；它**没有被选**，记在这里是为了让下一个读到这两行的人知道它是被权衡过的选项，
而不是没想到的选项。
