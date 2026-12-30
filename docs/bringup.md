# 第二阶段 · 内核和引导模块

后续的整板验收、内核复制和边界说明见[第三阶段](kernel-results.md)。本页保留早期独立构建的复现过程。

2026 年 12 月 29 日。测试目标为国行小米 Pad 7 Ultra，玄戒 O1，12 GB + 512 GB。原厂记录为澎湃 OS 4.0.6.0.XOXCNXM。上游[设备索引](https://github.com/UniXNU/UniXNU/blob/8d507acef18c003e276199af3a72edecf27fa881/devices.toml)收录了本项目。索引、构建结果及真机状态各自独立。

## 内核

使用 `macos-27.3-26C5035r` 配置，XNU 12377.121.6，16 KiB 页。上游主仓库、玄戒公共层和苹果开源内核版本见 [sources.json](../sources.json)。内核源码树应用 98 个架构补丁、1 个玄戒补丁、75 个系统补丁，涉及 185 个文件。临时索引得到 `9aacf61a3ebfb9065960254b537b1e8ccb68ca93`。这个值标识应用补丁后的源码，不标识内核二进制。

[第一次链接](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52534822799)缺五个符号。按依赖来源处理，原始仓库保持不变。

| 缺失符号 | 在构建副本中的处理 | 功能边界 |
|---|---|---|
| `arm64_platform_sleep_hook` | [处理器适配](../tools/stage_cpu.py)仅对禁用休眠的配置移除可选注册 | 未验证恢复和休眠 |
| `native_exit_trace` | [系统补丁整理](../tools/stage_os.py)跳过退出追踪片段，保留同一补丁的其他修改 | 无额外退出追踪 |
| `native_gpu_addon_stage` | 取消依赖另一平台图形组件的特殊映射 | 未提供图形加速 |
| `native_owner_root_accepted`、`native_owner_root_mount_device` | 不应用依赖该平台的特殊打开逻辑，保留原检查 | 未验证系统卷挂载 |

[第二次构建](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52537578646)通过链接、可执行文件和五项归档检查，在判断编译目标时失败。随后改为解析 Clang 记录中的参数数组，接受分开或合写的宏定义，拒绝目标冲突。同时检查内核的初始程序计数器，并用 [DarwinBoot 上游测试](https://github.com/UniXNU/UniXNU/tree/ef97191f9624513d043f72de91f778d8e3f4f3d3/drivers)编译实际解析函数检查同一个文件。

[新版验证记录](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52541077197)以实际运行的最后一步为准。只有 `status = passed`、`xnu_linked = true`、`darwinboot_parser_accepted = true` 和 `iokit_target` 指向 macOS 同时成立时，才算通过内核构建验收。没有执行构建步骤的排队超时不能说明内核兼容性。

在 Windows 上从公开分支重新克隆 `1a6fb89`，用已有固定依赖和本机同版本原厂缓存执行 `check.py --full`，通过 41 项测试、18 个芯片公共层程序和 174 个补丁检查。

GitHub 的 ARM 构建机曾多次未能分配。[内核流程](../.github/workflows/native-kernel.yml)现选用[公开仓库的标准 Intel 构建机](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)。编译目标仍须满足 ARM64e、16 KiB 和 macOS 目标宏三项要求。

## 固件链

[菜单源码](https://github.com/ayyy7128/Mu-XringO1/tree/f78cd0e96519a599ee89d1ab2446c45d2c2d318d)与第一阶段的内存测试分别固定。菜单的 `ENABLE_MACOS` 默认为 0。应用文件编号与菜单调用匹配。两模块使用相同的加载协议 `0f0a492e-5a6a-49f6-a1bf-743c87ab1cfe`。

| 独立检查 | 观察到的结果 | 还需核实 |
|---|---|---|
| [ARM64 UEFI 编译](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52538570793) | 应用 `UniXNU.efi` 为 100352 字节，入口偏移 `0x1000`。驱动 `DarwinBoot.efi` 为 41472 字节，入口偏移 `0x1030` | 板级构建所选库及实际驱动调度 |
| [独立固件卷](https://github.com/yanghoalin/UniXNU-jinghu/actions/runs/52539455859) | EDK II 生成 143360 字节的 FFS2 测试卷。按文件编号和类型取出两份 PE 文件，分别与本次链接结果逐字节一致 | 卷不含主板初始化和复位入口，不能刷写 |
| [应用交接](../tests/entry_replay.c) | 在电脑上编译上游 Volume、Toml、Config、Boot、Kext。模拟固件卷没有文件系统，第二个卷提供配置。核对 `\EFI\UniXNU\Payloads\kernel.macho`、卷句柄和板级参数。缺失协议、版本不支持或回调为空时拒绝交接 | 用测试回调截停，没有读取真实内核或访问硬盘 |

## 复现

完整主机检查见[第一阶段复现说明](reproduce.md)。在仓库根目录执行下列命令。各条构建链分开产出结果。

```sh
python3 tools/sources.py --kernel-only
python3 -m tools.native_kernel
# 下行在具备上游工具链的 macOS 构建机运行
python3 -m tools.native_kernel --link -j 3
# 包含板级归档，并独立比对 I/O 对象所需的外部符号
python3 -m tools.native_kernel --link --link-io --driver-objects -j 3
# 单独的块设备类联合链接实验
python3 -m tools.native_kernel --link --link-storage --driver-objects -j 3
# 增加 WHR 的固定版 O80Blit 源码和局部刷新适配器
python3 -m tools.peer_inputs --ultra-only
python3 -m tools.native_kernel --link --link-interop --driver-objects -j 3
```

以上链接命令按需要选择一条。三个附加配置使用不同的归档文件，后两种包含未经改写的存储父类和子类。它们仅用于链接诊断，不能用来启动设备。交叉测试及依赖许可见[跨项目对照](peers.md)。

[内核构建流程](../.github/workflows/native-kernel.yml)记录工具链和源码准备。`build/kernel-plan.json` 仅检查计划，`build/kernel-link.json` 单独记录链接和解析结果。`check.py --full` 的 `build/results.json` 始终只反映该次主机测试。各次运行的编译产物留在本次构建目录，托管执行器结束即清理，仓库未上传产物。

```sh
python3 -m firmware.edk.inputs --fetch --stage build/efi-src
python3 -m firmware.edk.pair
```

上面两条只核对源码与菜单。使用新的空目标路径，避免覆盖已有构建。继续构建须按 [UEFI 流程](../.github/workflows/uefi-pair.yml)在 Ubuntu 24.04 安装依赖，执行 `CLANGPDB` 编译和带 `--directory`、`--volume` 的检查。注意流程中 `device` 为本仓库，`jinghu-work` 在同级目录。

## 真机验收仍缺什么

1. 板级固件能经设备支持的开发途径启动，具备可恢复条件和可回读的日志。当前平板最后记录仍锁定。USB 调试只能在已启动的安卓环境中使用。
2. 确认最终内存表、保留区、可读文件卷和退出固件服务后的屏幕刷新。不能用 12 GB 标称容量推定连续可用范围。静态 32 MiB 内存盘区域也不足以直接照搬另两款设备的载荷布局。
3. 验证匹配的扩展、根卷和用户空间。内核入口、首条 XNU 日志、根卷挂载和桌面都应分别留证。当前没有上述真机证据。`board.toml` 继续保持 `example = true`。
