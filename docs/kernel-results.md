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

[第三次构建](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52668542436)用同次链接的实际文件跑通了 [DarwinBoot 复制代码](../tests/kernel_copy.c)。10 个段复制了 25,937,416 字节，映像跨度内其余 1,145,336 字节按预期清零。加入参数页、设备树和对齐空间后，共比对 27,115,520 字节。合成入口 `0x11153a490` 对应的四字节与原文件完全相同。没有调用固件分配器或执行入口。

## 板级固件

1. [独立卷](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52539455859)首先验证了引导程序及 DarwinBoot 的文件类型、入口与协议编号。
2. [首次整板检查](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52649895760)发现平台依赖配置缺少新版 Mu 的接口。[后续链接](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52651588194)仍有三个外部符号无法从该组合解析。整板实验改为采用与独立模块相同的底层仓库版本 `cfb93724a06ff86ff5ba971413368a7809ee42a5`。保留镜像验证与变量认证，普通驱动使用[只读时间接口](../firmware/edk/ReadOnlyTime/ReadOnlyTime.c)。配置选项本身不能证明零售机固件已接受这些代码。
3. [板级工作流](../.github/workflows/board-uefi.yml)启动于全新构建目录，只处理固件容器和内部模块，未调用 Android 镜像打包程序。各阶段产物不可混用。

后续还对齐了 Mu Plus 的图形状态枚举。固定版接口要求 USB 控制器类型作为首个参数，板级源文件在它前面多传了一个数值。仅对固定摘要的构建副本移除此项。实际整板结果以[构建日志](https://github.com/yanghoalin/UniXNU-jinghu/actions/workflows/board-uefi.yml)为准。

### 两次整板读回

[首次生成固件](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52654379435)时，检查程序未处理 `GenSec` 在内层卷前插入的对齐段。修正后只接受长度与卷头对齐要求相符、内容全零的单个填充段。解压所得卷仍须与 `FVMAIN.Fv` 逐字节一致。没有改动打包规则。

| 公开记录 | 读回结果 |
|---|---|
| [388bf7e](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52667874584) | 主卷 47 个文件。UniXNU、DarwinBoot、O1FdtDxe、O1GopDxe、O1PmicKeyDxe、O1UfsDxe 和 O1AcpiDxe 与各自链接产物逐字节一致 |
| [4a9dd14](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52670156821) | 新增 DiskIoDxe、PartitionDxe、Fat，累计核对 10 个。早期清单 12 项中，设备树第 11，图形输出第 12 |

两个固件容器均为 4,194,304 字节，解压后的主卷为 5,521,408 字节。第二次外层已用 1,047,864 字节。内外层使用率分别基于不同容量。重复检查的七个模块摘要均相同，整个容器的摘要不同。第二次容器的 SHA-256 为 `cd03dc867119104d0159fa8bf4be65c7e81fbe9b4182009ebfe6495c5f0bb7a3`。

复现时从新目录运行 [Ubuntu 24.04 构建步骤](../.github/workflows/board-uefi.yml)。`ENABLE_MACOS=1` 和 `ENABLE_SECUREBOOT=1` 都是编译选项。`build/board-sources.json` 记录依赖版本，`build/board-result.json` 单列嵌入模块、早期清单和接口。主机侧 `check.py --full` 不生成整板固件。

### 文件卷的边界

[检查代码](../firmware/edk/board_route.py)在 O1UfsDxe、DiskIoDxe、PartitionDxe、Fat、UniXNU 和 DarwinBoot 的 PE 映射节找到对应的协议编号，包括块设备、磁盘和简单文件系统。尚未观察到这些驱动在平板上依次运行，也没有打开真实分区。

[O1UfsDxe](https://github.com/ayyy7128/Mu-XringO1/blob/f78cd0e96519a599ee89d1ab2446c45d2c2d318d/Silicon/Xring/O1Pkg/Drivers/O1UfsDxe/O1UfsDxe.c)固定选择逻辑单元 2，写入请求返回 `EFI_WRITE_PROTECTED`。不能据此把整个固件视为只读。[O1AcpiDxe](https://github.com/ayyy7128/Mu-XringO1/blob/f78cd0e96519a599ee89d1ab2446c45d2c2d318d/Silicon/Xring/O1Pkg/Drivers/O1AcpiDxe/O1AcpiDxe.c#L196-L323)含有打开、创建和写入 `O1USB.LOG` 的逻辑，是否能写入取决于运行时可见的文件卷。本轮仅编译和检查文件。独立的[只读诊断程序](../firmware/probe.c)另行编译。

### 如何分别复核内核和驱动

按[内核准备流程](bringup.md)获取固定版本的源码和工具链。在临时 Mac 上使用 `python3 -u -m tools.native_kernel --link --driver-objects -j 3`。`build/kernel-link.json` 先记录内核及离线复制结果，`build/driver-objects.json` 再记录两个独立目标文件。省略 `--driver-objects` 可只验证内核。

[主机复制测试](../tools/linked_copy.py)使用同一份 Mach-O 和生成的 O80 设备树，提取固定版 DarwinBoot 的解析器、布局函数与实际复制片段，在普通进程的堆缓冲区中运行。只分配用到的前缀。入口处四字节、所有段、清零区、第二版启动参数、设备树和边缘保护字节均单独或整体比对。视频为空，启动文字为合成的 `-v`，没有 EFI 内存分配和内核跳转。

`NativeGOPPresenter.cpp` 和 `XringUfs.cpp` 按同一次编译的 IOKit 参数检查。只比较 ARM64e 架构、部署版本及外部符号名。名称出现不能证明实际链接条件、类布局、设备匹配和运行时行为。两份对象不会写回内核。

### 第四次内核构建和两个独立驱动

[b4fb82f 的日志](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52669763314)再次通过了链接、解析和 27,115,520 字节的复制检查。第三次和第四次的十个段起点、文件位置、映射长度和文件长度均相同。九个段的文件摘要一致，包括 `__TEXT_EXEC`。仅 `__TEXT` 的摘要不同。该段还包含头部和常量。仅凭摘要无法把差异归因到时间戳或某条指令。

两份独立目标文件使用本次 `IOPlatformExpert.cpp` 的编译参数，部署标记均为平台 2、版本 27.0，与本次 IOKit 原件一致。内核符号表中统计到 24,462 个外部定义名称。

| 独立目标 | 文件字节 | 内核中匹配的必需名称 | 仍缺的部分 |
|---|---:|---:|---|
| [XringUfs](https://github.com/liang1228/UniXNU-xring-o1-common/blob/42939304126d8d211d0a5f234c2f0ec7cd6487be/drivers/XringUfs/XringUfs.cpp) | 180,360 | 22 / 22 | 还没把该对象接入内核。块设备、分区与系统挂载属于后续层次 |
| [NativeGOPPresenter](https://github.com/UniXNU/GopFramebuffer/blob/c24022f03d812b2d7637825fe3e91896d6bba100/NativeGOPPresenter.cpp#L228) | 272,064 | 351 / 352 | `_native_legacy_gpu_complete` 缺失，完成与取消两条路径都引用该回调 |

本次内核没有定义两个样本的入口符号。存储结果只涵盖 `XringUfs.cpp`，没有编译全部块存储层。显示回调的[真实实现](https://github.com/UniXNU/GopFramebuffer/blob/c24022f03d812b2d7637825fe3e91896d6bba100/NativeLegacyDisplay.cpp#L4052)调用显示对象的 `gpuComplete`。同一源文件还需要生成的 `OriginalLegacyFramebufferABI.h`。当前固定的子模块中没有这个头文件。[上游验收代码](https://github.com/UniXNU/UniXNU/blob/ef97191f9624513d043f72de91f778d8e3f4f3d3/scripts/check-native-legacy-display.py#L26)会核对生成件的摘要。后续需要核实与当前系统相符的接口及生成来源，再测试两个对象的实际链接和完成通知。

## 第五次构建加入板级归档

[4ba37eb 的构建记录](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52755254000)在五个基础归档外加入了 215,528 字节的 `libJinghuIO.a`。四个成员分别是公共层的 `XringUfs.o` 和本项目的 `jh_frame.o`、`jh_spi.o`、`jh_info.o`。在最终的 ARM64e 可执行文件中核对到一个只读 UFS 入口和九个汇顶函数的定义。没有调用或注册这些函数。

本次内核 25,942,704 字节，SHA-256 为 `f992b1385030b33b4dd547d2eef0314b877af33bc5283b21d929220c249672be`。DarwinBoot 离线复制十个段，检查范围 27,115,520 字节，含 1,140,048 个零填充字节。入口指令一致。块设备类、显示提交和系统扩展未链接。显示回调仍缺失。

在[原生编译环境](bringup.md)中执行 `python3 -m tools.native_kernel --link --link-io --driver-objects -j 3`。省略 `--link-io` 可保留基础内核。只需要复核块层行为时用[主机回放](storage.md)，无需 Mac。

## 第六次构建核对只读块设备与显示

[a6b24c3 的构建记录](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52758334974)中，板级归档为 224,624 字节，新增整帧查表、分段转换和整帧提交三个函数。最终 ARM64e 内核为 25,959,728 字节，定义了预期的全部 13 个函数。SHA-256 为 `b34d670bc41c2eeadd931ef1cf9b0c2a8cf6aa1bcdd3cd88809d4871e08db957`。DarwinBoot 在主机上读回 10 个段，核对范围为 27,131,904 字节，入口指令一致。没有执行内核。

| 独立编译的对象 | 内核提供的必需符号名 | 还需核对 |
|---|---:|---|
| XringUfs | 22 / 22 | 已有底层入口，未调用 |
| XringUfsBlock | 309 / 347 | 余下 38 个名称均由下一行的公开父类定义 |
| IOBlockStorageDevice | 301 / 301 | 需要联合链接并核对类初始化顺序 |
| NativeGOPPresenter | 351 / 352 | 仍缺 `_native_legacy_gpu_complete` |

块设备与父类之间没有重名的外部定义。把内核和两个对象的定义放在一起比较后，没有剩余的必需导入名。这次没有把这两个类链接进内核。名称相符无法证明二进制接口、类注册、设备匹配或根卷挂载可用。整帧暂存也没有接入实际刷新路径。

## 第七次构建联合链接只读存储类

[1082d0e 的构建记录](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52772483224)用 `--link-storage` 将公开的 `IOBlockStorageDevice` 与公共层的 `XringUfsBlock` 一同编入 `libJinghuStorage.a`，归档为 739,504 字节。没有改写两个类的实现。内核读回 17 个预期符号，包括两个虚表、分配入口和写保护测试入口。独立编译的子类和父类分别匹配 347/347 与 301/301 个必需导入名。

本次 ARM64e 内核 25,996,728 字节，SHA-256 为 `01f0a2e201238903319e6a3abdcfa641f2f73f1b9500e0d102a2582c51e5a507`。DarwinBoot 离线核对 10 个段，共 27,164,672 字节。入口字节一致。

## 第八次构建加入触控与局部刷新

[0321a37 的构建记录](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52776034460)加入本项目的整数触控解码、变化区域提交及 [WHR 的 O80Blit](https://github.com/WHR6666-creater/pad7ultra2macos27.3/tree/805ef8ca22bd5f60da5438612a958757929d7eb0/boards/jinghu/bringup)。`libJinghuInterop.a` 为 772,240 字节。最终文件中找到预期的 22 个外部符号，其中两个是虚表。`NativeGOPPresenter` 仍缺 `_native_legacy_gpu_complete`。

内核 26,014,888 字节，SHA-256 为 `0203b4a9d62729c4185e60cc911af0a7bc8fd3865f2b70d60db6c3b956751a43`。DarwinBoot 离线核对 10 个段，共 27,181,056 字节，入口字节一致。找到两个存储类的初始化函数名。三个 `__mod_init_func` 节各有 102、1、1 个位置，按普通 64 位指针直接比较没有命中，无法据此判断初始化顺序。

在[原生编译环境](bringup.md)中，先运行 `python3 -m tools.peer_inputs --ultra-only`，再用 `python3 -m tools.native_kernel --link --link-interop --driver-objects -j 3`。只做主机回放可直接看[协作样本](peers.md)、[显示退出时序](firmware-events.md)和[存储查找](storage.md)。[两种架构的 Linux 检查](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52779825632)都通过了五组固件事件、九组退出路径与 17 组内存对照。两台机器生成的样本包与 Windows 上逐字节相同。

## 仍待验证

- 固定版 Mu 在四种[合成保留区布局](ram-review.md)下与保守估算存在差异。还缺同一次启动的设备树、EFI 内存表和可读文件卷。
- 当前的原生内核没有预链接系统扩展，没有匹配的可挂载系统卷。处理器启动、中断、存储、持续刷新和输入仍待真机验证。
- 尚无本机可用的受支持开发引导入口。USB 调试依赖已经运行的安卓系统。项目继续保留 `example = true`，没有可刷写的启动镜像。
