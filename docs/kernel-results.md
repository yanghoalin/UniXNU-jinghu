# 第三阶段 · O80 与原生内核

2026 年 12 月 30 日。国行小米 Pad 7 Ultra，玄戒 O1，12 GB + 512 GB。最后一次设备记录仍是原厂锁定状态。本阶段没有读取或改动平板。

## 内核验收

[构建记录](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52649192319)对应提交 [e4a3db4](https://github.com/yanghoalin/UniXNU-jinghu/commit/e4a3db4ff5d71f5cc5552e56cb1af95a1adaa2ce)。GitHub 提供临时 Intel Mac 编译公开源码。目标是 ARM64e，DarwinBoot 上游测试在电脑上调用其实际 Mach-O 解析函数读取了本次生成的同一份内核文件。

| 核验项 | 实际输出 |
|---|---|
| 系统配置 | `macos-27.3-26C5035r`，IOKit 编译参数含 `-DXNU_TARGET_OS_OSX` |
| 公开源码 | XNU 12377.121.6，源版本 `ac9718fb1af618d5ce8678d0dc6e8a58f252216f`，174 个补丁 |
| 目标文件 | `arm64e`，`MH_EXECUTE`，25,937,416 字节，配置页大小 16 KiB |
| 线程入口 | `0xfffffff00753a490`，位于 `__TEXT_EXEC`，文件偏移 5,465,232 |
| 归档 | 两个内核密码库归档、ArmDTPlatform、玄戒 ArmCpu、内核线程库均生成 |
| 本次文件 SHA-256 | `6aab43886724dd869dfce1ae8b4d7e4016aa301c3e6709f471f3fc4e1376c042` |

该摘要只标识这次产物。编译记录与检查结果保留在日志中，没有发布二进制文件。复现命令见[第二阶段](bringup.md)。[上游版本说明](https://github.com/UniXNU/UniXNU/blob/ef97191f9624513d043f72de91f778d8e3f4f3d3/profiles/os/macos-27.3-26C5035r/profile.toml)区分了公开源码和原版缓存中的 XNU 13432.60.57。现有结果不能证明与所有系统扩展兼容。

[第二次完整构建](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52652010688)复现了文件长度和线程入口，二进制摘要不同，尚未定位差异。DarwinBoot 的布局代码使用实际映像跨度和 15,672 字节的设备树，将内核、参数与设备树放入 3 GiB 合成窗口。起始偏移为 `0x1004000`，共用 27,115,520 字节。没有为真实硬件分配内存，也未放入系统卷或扩展。

## 板级固件

1. [独立卷](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52539455859)首先验证了引导程序及 DarwinBoot 的文件类型、入口与协议编号。
2. [首次整板检查](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52649895760)发现平台依赖配置缺少新版 Mu 的接口。[后续链接](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52651588194)仍有三个外部符号无法从该组合解析。整板实验改为采用与独立模块相同的底层仓库版本 `cfb93724a06ff86ff5ba971413368a7809ee42a5`。保留镜像验证与变量认证，普通驱动使用[只读时间接口](../firmware/edk/ReadOnlyTime/ReadOnlyTime.c)。配置选项本身不能证明零售机固件已接受这些代码。
3. [板级工作流](../.github/workflows/board-uefi.yml)启动于全新构建目录，只处理固件容器和内部模块，未调用 Android 镜像打包程序。各阶段产物不可混用。

后续还对齐了 Mu Plus 的图形状态枚举。固定版接口要求 USB 控制器类型作为首个参数，板级源文件在它前面多传了一个数值。仅对固定摘要的构建副本移除此项。实际整板结果以[构建日志](https://github.com/yanghoalin/UniXNU-jinghu/actions/workflows/board-uefi.yml)为准。

## 仍待验证

- 固定版 Mu 在四种[合成保留区布局](ram-review.md)下与保守估算存在差异。还缺同一次启动的设备树、EFI 内存表和可读文件卷。
- 当前的原生内核没有预链接系统扩展，没有匹配的可挂载系统卷。处理器启动、中断、存储、持续刷新和输入仍待真机验证。
- 尚无本机可用的受支持开发引导入口。USB 调试依赖已经运行的安卓系统。项目继续保留 `example = true`，没有可刷写的启动镜像。
