# 复核同机型的 Boot 140

2026 年 12 月 31 日（北京时间）。[ayyy7128 的同名项目](https://github.com/ayyy7128/UniXNU-jinghu/blob/ca403ec3a7b808e993f474332539dc1958875a9a/README.md)与本仓库独立。其[移植记录](https://github.com/ayyy7128/UniXNU-jinghu/blob/ca403ec3a7b808e993f474332539dc1958875a9a/porting.toml)报告 12 GB Ultra 在 macOS 27.3（26C5035r）上已进入桌面，使用约 9.35 GiB 内存。作者同时记录了地图和天气渲染异常。该记录给出了命令与作者报告的结果，本项目尚未在平板上重现。下列复核全部在主机上进行。

## 哪些输入可以复用

| 核对项 | 结果 |
|---|---|
| 设备和版本 | [对方设备树](https://github.com/ayyy7128/UniXNU-jinghu/blob/ca403ec3a7b808e993f474332539dc1958875a9a/dts/jinghu.dts)注明原厂 OS4.0.5.0.XOXCNXM。我们的 [12 GB 样本](ram-sample.md)为 OS4.0.6.0.XOXCNXM。九项 [基础依赖](https://github.com/ayyy7128/UniXNU-jinghu/blob/ca403ec3a7b808e993f474332539dc1958875a9a/unixnu.lock)与本仓库相同，都是 16 KiB 内核页。安卓的 4 KiB 页另算 |
| 源码补丁 | 在固定的 [UniXNU 框架](https://github.com/UniXNU/UniXNU/tree/ef97191f9624513d043f72de91f778d8e3f4f3d3)及对应驱动版本上，[五份补丁](https://github.com/ayyy7128/UniXNU-jinghu/blob/ca403ec3a7b808e993f474332539dc1958875a9a/patches/upstream)均在临时索引中通过，并核对生成树。Windows 下直接使用自动换行后的文件会产生假冲突，测试读取 Git 原始内容 |
| 显示 | 从 sheng 仓库同系统版本的接口描述生成头文件，原版和 Ultra 修改版都编译成 ARM64e 对象。[内核验收](kernel-results.md)列出独立链接的剩余依赖 |
| 输入 | 原作者的完整帧读取函数经内存总线运行，[对照了 48 个矩阵和纯笔帧](thp.md)。外设状态和系统事件仍未知 |
| 存储 | 原测试需要盘头样本。[合成输入](storage.md)可无设备运行。对方的专用多系统分区和 EFI 卷不能假设存在于本机 |

作者在 [12 月 31 日 16:29 的更新](https://github.com/ayyy7128/UniXNU-jinghu/commit/1a1be5bd95290b0d36da677ae6d628a89ad209a8)只改了两个系统脚本。对照版本固定在 `ca403ec`。另用当时的[框架主分支](https://github.com/UniXNU/UniXNU/tree/061e9f2b7545d7fbe5771ced7fb11b8daef902b6)核对，主框架补丁在两个子模块指针处已经不匹配。这里的五份通过仅限上表组合。

## 双内存区补丁应与哪个文件比较

[板级配置](https://github.com/ayyy7128/UniXNU-jinghu/blob/ca403ec3a7b808e993f474332539dc1958875a9a/board.toml)指定架构、系统前置、系统、设备四层。按[实际清单](https://github.com/ayyy7128/UniXNU-jinghu/blob/ca403ec3a7b808e993f474332539dc1958875a9a/patches/xnu/series)依次应用 98、1、77、9 项，共 185 项，得到树 `4c44583efdb4a86a658b81c1b25ca01c807813c8`。目录中 09 至 12 号文件未列入这个入口，另行构建的步骤仍有可能使用它们。

[10 号双内存区补丁](https://github.com/ayyy7128/UniXNU-jinghu/blob/ca403ec3a7b808e993f474332539dc1958875a9a/patches/xnu/10-jinghu-pmap-dualbank-wc-flushpoc.patch)从苹果原始 `pmap.c` 导出。它包含已被其他补丁修改的上下文。把它直接追加到 185 项后，首个冲突在第 84 行。我们按下表独立生成两个文件，再比较差异。

| 输入 | `osfmk/arm/pmap/pmap.c` 的 SHA-256 |
|---|---|
| [原始 XNU](https://github.com/apple-oss-distributions/xnu/blob/ac9718fb1af618d5ce8678d0dc6e8a58f252216f/osfmk/arm/pmap/pmap.c) | `90312d444fae75ef692106aa0ce755bfcf046395fe39d0c8bda72077d2adb9f0` |
| 对方的 185 项或本项目的 174 项 | `d7934688ca1e94e4ae1412a14f9b5519a4fdac5569f78241928d19d38dd33e57` |
| 原始文件加 10 号补丁，或上述任一基线加三处增量 | `ec4a3e966f59c45652cacae6b0801a19453d6a7314f355ed55b12d1be88ded7c` |

三处差异涉及内存属性映射、何时进入批量缓存刷新流程，以及实际执行的刷新操作。对应上游讨论 [#464](https://github.com/UniXNU/UniXNU/pull/464) 与 [#465](https://github.com/UniXNU/UniXNU/pull/465)。本项目按文件内容核对，未假定这两个提案已经合入。[增量生成器](../tools/o80_pmap.py)只允许修改上述文件。再应用一次后完整比对目标摘要，原始检出和默认构建不变。

## 在主机上复现

需要 Python 3.11 以上、Git 和 GCC。先在本仓库根目录准备依赖。后两条计划命令需要[完整构建计划环境](bringup.md)。

```sh
python -X utf8 tools/sources.py --kernel-only
python -X utf8 -m tools.display_abi --fetch
python -X utf8 -m tools.board_layers --fetch
python -X utf8 -m tools.board_series
python -X utf8 -m tools.boot140_storage
python -X utf8 -m tools.boot140_touch
python -X utf8 -m tools.peer_inputs --ultra-only
python -X utf8 -m tools.native_kernel --link-interop --boot140-pmap
```

最后一条只生成 175 项构建计划和 `build/o80-pmap/dual-bank-delta.patch`。默认 174 项仍能单独复现。该文件是从上游输入生成的差异，不作为原创 MIT 代码分发。对方 185 项的重放只检查构建输入，不编译其整套系统。可另查[本项目 175 项的实际内核构建](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52931585723)和[两种 Linux 架构的对照结果](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52933235925)。

## 内存数字为何不一致

| 来源 | 记录的数字 | 解释范围 |
|---|---|---|
| 本机同版本原厂包，合并后的静态设备树 | 3 + 4 + 1 GiB | 静态描述共 8 GiB，无法代表开机后可用内存 |
| 本机此前的安卓只读记录 | `MemTotal` 为 11,837,944 KiB | 操作系统可见容量，缺物理地址和对应的同次启动内存表 |
| 对方设备树注释，OS4.0.5.0 | 3 + 8 + 1 GiB | 作者描述的三段物理内存。实际给 XNU 的设备树主段为 8 GiB 减 8 KiB |
| 对方板级参数和移植记录 | 主窗口请求 8,000 MiB，另加外部区间，报告总计约 9.35 GiB | 窗口大小是请求值，最终接纳量需另查。不能把 8,000 MiB 与 9.35 GiB 相加 |

本项目保留 3 GiB 离线窗口。即使源码逐字节相同，还需要同一启动周期的 EFI 内存表、排除项与实际接纳的外部区间，才能验证容量、缓存一致性和多核稳定性。安卓可见内存、原厂静态设备树、作者使用的两段内存要分别记录。

## 最适合一起核对的三件事

1. 确认实际构建是否在清单之外应用双内存区改动。提供 `pmap.c` 的文件摘要即可，无需提交内核。
2. 在独立环境运行[分区样本脚本](../tools/partition_fixture.py)和原测试。无需提供真实磁盘数据。
3. 对照[完整触控帧](thp.md)的类型、长度、矩阵起点和按下时序。只分享计数或合成帧，省去真实手势和设备标识。
