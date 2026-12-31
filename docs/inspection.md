# 小米 Pad 7 Ultra 原生 macOS 移植评估

**第一阶段 · 2026 年 12 月 27 日 · 国行 12 GB + 512 GB · 澎湃 OS 4.0.6.0.XOXCNXM**

以下为第一阶段历史数据。2026 年 12 月 31 日已找到[同机型 Boot 140 源码和作者的启动记录](boot140.md)。当前验证结果见[内核与固件验收](kernel-results.md)。早期的检索结果仅反映当时情况。

## 第一阶段验证范围

**还不能把 macOS 安装到这台平板。** 已完成 Ultra 的[原生内核链接、离线复制和整板固件读回](kernel-results.md)。此前核对过本机安卓信息和同版更新包。尚无匹配的系统卷和真机启动记录，无法判断桌面流畅度。没有改动平板分区、启动槽或引导锁。

眼下最值得投入的是让固件可靠地把硬件信息和系统文件交给启动程序，取得第一条内核日志。成败还取决于后续的屏幕持续刷新、存储与图形加速。**现有证据不支持“玄戒 O1 天生跑不了 macOS”的结论。** 目前也没有这台 Ultra 启动失败的日志，下面列出的是已复现的接口差异和待验证事项。

### 6S Pro 的成果能迁移多少

| 对照机型 | 公开证据 | 能用在 Ultra 上的部分 |
|---|---|---|
| [Pad 6S Pro，sheng](https://github.com/UniXNU/UniXNU-sheng/blob/57c106525f340cb869d4f6f98501bc7a1fcbc054/README.zh-CN.md) | 项目作者报告 macOS 27.3 的桌面、Adreno 740 加速、屏幕、触控、UFS 等可用。芯片为高通 SM8550 | 系统配置、打包顺序、启动程序和桌面验收方法有参考价值。高通图形、显示、外设代码需要换成玄戒或 Ultra 的实现 |
| [Pad 7S Pro，violin](https://github.com/liang1228/UniXNU-violin/blob/a098e1f93b9424e20e7449a4d91c9d0248af3c5b/README.zh-CN.md#L50-L58) | 同为玄戒 O1，项目报告已原生引导 iPadOS 27.0.1。其状态表明确把 macOS 27.3 列为待实机联调 | 处理器、总线和部分固件是最接近的起点。其内存模板、液晶面板、联咏触控与 Ultra 有实质差别 |
| [Pad 7 Ultra，jinghu](https://github.com/ayyy7128/Mu-XringO1) | 有面向 Ultra 的社区 UEFI。按 `UniXNU jinghu`、`"Pad 7 Ultra" UniXNU` 和相关上游问题检索，未找到能核实的公开整机 macOS 启动包 | 可利用已有的板级内存表、屏幕和设备树交接代码。该固件的存在不能证明 macOS 已启动 |

上述机型的公开成果来自作者说明。本次没有操作另外两款平板。只沿原生路线分析，未用虚拟机运行 macOS。

### 同一个系统版本下的代码差距

选取三个项目都能解析的 `macos-27.3-26C5035r` 配置。分别读取板级文件及其系统覆盖项，避免拿 7S Pro 默认的 iPadOS 配置比较。6S Pro 使用 [v1.0.0 对应提交](https://github.com/UniXNU/UniXNU-sheng/blob/57c106525f340cb869d4f6f98501bc7a1fcbc054/board.toml)，7S Pro 使用 [a098e1f](https://github.com/liang1228/UniXNU-violin/blob/a098e1f93b9424e20e7449a4d91c9d0248af3c5b/board.toml#L85-L117)。这里只对照各自声明，本次没有重建 6S Pro 的发布环境。

| 配置 | 显式列出的组件 | 内核归档条目 | 说明 |
|---|---:|---:|---|
| 6S Pro | 20 | 17 | 含本机存储、图形、无线、触控等组件 |
| 7S Pro | 6 | 7 | 额外含 `AppleKeyStoreState`，不少功能另有板级脚本 |
| 本次 Ultra 实验配置 | 5 | 5 | 已构建五个归档并链接 ARM64e 内核。列表中选中显示组件不代表它已链接 |

三者共有 `ArmDTPlatform`、`ArmCpu`、`XnuPrelink`、`DarwinBoot`、`GopFramebuffer` 五个名称。Ultra 的处理器模块实际来自玄戒公共仓库。名称相同不保证实现相同，也不能将 5/20 或 5/6 当作完成百分比。`configuration.reference_comparison` 列出逐项差异，`component_revisions_used` 记录实际使用的版本，另列组件目录的默认版本供核查。

## 证据从哪里来

**安卓观察**　前次 USB 调试只读采集记录为型号 `25032RP42C`、代号 `jinghu`，安卓 17，内核 6.18.21，安卓页大小 4 KiB，系统可见内存 11,837,944 KiB。10 个处理器核心，Mali-G925-Immortalis，屏幕 2136 × 3200，汇顶触控 10 个槽，原始坐标覆盖 0–21359 与 0–31999。未能取得运行时设备树及完整物理内存映射。

**分区范围未知**　其他设备的分区和空闲槽位假设不适用于 Ultra。项目不收集槽位和分区别名。

**同版原厂包**　按[国行版本目录](https://xmfirmwareupdater.com/hyperos/jinghu/stable/OS4.0.6.0.XOXCNXM/)匹配到 `jinghu-ota_full-OS4.0.6.0.XOXCNXM-user-17.0-edf6d4521a.zip`。从小米更新服务器分段读取，原始文件标称 8,662,033,919 字节。完整回放只用 70 段、16,179,872 字节。核对了元数据、69 个操作的数据摘要和两份完整分区文件的清单摘要。重建 `vendor_boot` 96 MiB 和 `dtbo` 24 MiB，另外从 `vendor`、`odm` 只读取七份所需文件。未核验整包或数字签名，没有从平板导出分区。不能据此认定本机运行中的每个固件文件与更新包相同。

**硬件描述**　从八个设备树覆盖项中按 `XiaoMi,Xring_o1-o80-pad` 唯一匹配，得到从零计数的第 6 项，编号 `0x09080101`。合并结果 522,795 字节，核对处理器编号、中断、计时器、闪存、触控和面板。出厂静态描述可能由引导程序在启动时改写。

## 目前最关键的三个工程问题

### 1. 固件能找到系统文件吗

[Ultra 社区固件](https://github.com/ayyy7128/Mu-XringO1/blob/d2056215c99dee6fc2facd9a0a2dd2490889603b/Silicon/Xring/O1Pkg/Drivers/O1FdtDxe/O1FdtDxe.c#L35-L49)把设备树副本放进标准配置表。[UniXNU 内存盘驱动](https://github.com/UniXNU/UniXNU/blob/ef97191f9624513d043f72de91f778d8e3f4f3d3/package/UniXNUPkg/Driver/UniXNURamDiskDxe/UniXNURamDiskDxe.c#L324-L354)先找一条特定的固件交接记录（HOB）。[7S Pro 的固件](https://github.com/liang1228/uefi-violin/blob/3d3c271134112473363ab51a3f62996f451a2383/Platforms/Xiaomi/ViolinPkg/Library/ViolinPlatformPeiLib/ViolinPlatformPeiLib.c#L70-L74)会构建这条记录。

电脑上提取两段实际入口代码，用模拟服务替代硬件。只给配置表时，驱动返回成功，调用“发布内存盘”函数 **0 次**。加入匹配的模拟交接记录后调用 **1 次**。计数器代替了真实发布函数，未读取载荷、固定邮箱地址或实际存储。该结果足以说明不能仅看返回码。还需确认完整固件是否另有交接记录，以及载荷是否确实存在。

**建议优先验证文件卷路径。** [Ultra 固件清单](https://github.com/ayyy7128/Mu-XringO1/blob/d2056215c99dee6fc2facd9a0a2dd2490889603b/Platforms/Xiaomi/jinghuPkg/Include/DXE.inc#L26-L34)列出 UFS、磁盘、分区和 FAT 驱动。[UniXNU 配置加载器](https://github.com/UniXNU/UniXNU/blob/ef97191f9624513d043f72de91f778d8e3f4f3d3/package/UniXNUPkg/Library/UniXNULib/Config.c#L1509-L1577)会先查自身来源卷，再枚举固件文件系统。把原版 `Config.c`、`Volume.c`、`Toml.c` 接到两个内存模拟卷，7 个用例通过，包括来源卷优先、缺失、枚举顺序、读取失败和语法错误。测试只允许只读打开，提供的有效配置只有“返回固件”。尚未在真实 UFS 上读文件、加载内核或挂载 macOS 系统卷。

另有一个尺寸差异。社区固件静态列出的启动内存盘保留区为 32 MiB，7S Pro 和 6S Pro 的逻辑载荷容量分别是 96 和 256 MiB。逻辑容量、打包后的字节数和实际分配方式各不相同，不能据此下结论说启动盘一定放不下。

### 2. 内核启动时实际能拿到多少连续内存

| 来源 | 实际含义 |
|---|---|
| 机器标称 12 GB，安卓报告 11,837,944 KiB | 能确认容量级别，不能推出物理地址和启动时空闲区 |
| O80 同版静态设备树 | 三段为 0–3 GiB、4–8 GiB、32–33 GiB，合计 8 GiB。属于固件文件里尚未动态修正的数据 |
| [社区固件内存表](https://github.com/ayyy7128/Mu-XringO1/blob/d2056215c99dee6fc2facd9a0a2dd2490889603b/Platforms/Xiaomi/jinghuPkg/Library/MemoryMapLib/MemoryMapLib.c#L23-L39) | 12 GiB 的回退值。第二段 8 GiB，扣除起始 192 MiB 和尾部 8 KiB，主区为 `[0x10C000000, 0x2FFFFE000)`，共 8,388,599,808 字节 |
| 7S Pro 的 16 GiB 模板 | 总窗口 11.75 GiB。仅 8 GiB 内核自有窗口就比上行的连续主区多出 201,334,784 字节，即 192 MiB 加 8 KiB |

[Mu 的动态内存检测](https://github.com/ayyy7128/Mu-XringO1/blob/d2056215c99dee6fc2facd9a0a2dd2490889603b/Silicon/Xring/O1Pkg/Include/O1DynamicRam.h)会尝试从引导程序传入的设备树确定容量。用原版解析器回放静态 O80 文件，读到 8 GiB，第二段可用上界为 0x1FFFFE000。12 GiB 合成样本的上界为 0x2FFFFE000。另一份同容量样本在 0x1E8000000 增加保留区，上界随之降低，侵入离线窗口 128 MiB。十组样本中有两组预期拒绝。这里没有执行固件的物理地址交接函数。

本次只用两种静态描述的交集构造 3.5 GiB 样本，内核窗口取 3 GiB。样本避开 26 个固定保留项。另有 10 项只给大小和分配范围，其中 6 项允许落入这个窗口，合计 656 MiB。实际位置未知，不能直接相减求可用量。

[DarwinBoot 分配代码](https://github.com/UniXNU/DarwinBoot/blob/28bf7aead2e1aa5db8433c58db5d3c9bad8bc71d/DarwinBootPkg/Driver/DarwinBoot.c#L565-L619)已通过 12 个定向案例与 [4,096 次容量对照](ram-review.md)。在同一个主区样本中，零偏移时首选 `0x10C000000`，用已链接内核的偏移则首选 `0x10D004000`。两者与测试设备树的 `0x110000000` 均不同。**设备树样本不会强制分配器选用同一地址。** 必须在实际启动环境核对最终设备树、动态保留、固件描述符和内核偏移。这些地址只用于主机测试。

### 3. 屏幕能一直刷新吗

同版固件中查到四项面板配置，都属于双路 DSI 命令模式。重复项不能解释成四种独立屏幕。对比 [Ultra 面板定义](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0b426219a9a24b56c1593ebc84edb8a3f3b897b0/xring-dts/O1/panel/dsi_panel_o80_42_02_0a_p3_dualdsi_dsc_cmd.dtsi#L12)和 [7S Pro 面板定义](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/99a9aff00a2856f065954672660bd0fe0ad0a064/xring-dts/O1/panel/dsi_panel_o81a_36_02_0a_dualdsi_dsc_lcd_video.dtsi#L12)，屏幕持续刷新的机制需要分开处理。

在模拟服务下执行 [O1 固件的刷新回调](https://github.com/ayyy7128/Mu-XringO1/blob/d2056215c99dee6fc2facd9a0a2dd2490889603b/Silicon/Xring/O1Pkg/Drivers/O1GopDxe/O1GopDxe.c#L451-L464)，定时器周期约 33.33 毫秒，即每秒约 30 次。这只是固件提交节奏，不能推断屏幕硬件刷新率。固件[退出启动服务](https://github.com/ayyy7128/Mu-XringO1/blob/d2056215c99dee6fc2facd9a0a2dd2490889603b/Silicon/Xring/O1Pkg/Drivers/O1GopDxe/O1GopDxe.c#L158-L173)时取消定时器。测试验证了取消后该路径不再提交画面。DarwinBoot 视频参数检查接受了 3 组有效输入，拒绝了 6 组异常输入。仍需验证实际扫描输出，编写内核阶段的刷新接管、同步和错误恢复。

判定成功要看退出固件服务后持续变化的序号或移动图形。只点亮一次开机图，即使地址和分辨率都对，也无法证明桌面可以正常更新。

## 已完成的代码和验证

### 内核及处理器

针对 [UniXNU 主仓库](https://github.com/UniXNU/UniXNU/tree/ef97191f9624513d043f72de91f778d8e3f4f3d3)和 [O1 公共补丁](https://github.com/liang1228/UniXNU-xring-o1-common/tree/42939304126d8d211d0a5f234c2f0ec7cd6487be/patches/xnu)，本次在临时 Git 索引中将 98 个架构补丁、1 个 O1 补丁、77 个系统补丁按顺序应用到固定的 XNU 源码。共涉及 187 个文件，结果树为 `92d3fe2fd2d37f5e404d34058d090300fcba8cfd`。系统进度日志补丁中有一个依赖 6S Pro 专用函数的片段，在生成的测试副本中去掉了两次日志调用。上游受跟踪文件保持原状。

先只叠加架构补丁，再对 10 个 O1 补丁逐一独立检查，8 个能匹配文本，2 个有上下文冲突。逐个匹配不能证明整组兼容。以下为当前取舍，后续按实机日志调整。

| 序号 | 检查结果 | 此次决定 |
|---|---|---|
| 01 | 匹配 | 新架构层已有处理器编号的 24 位掩码，先不用旧的 16 位改法 |
| 02 | 冲突 | 旧补丁以 8 核上限为前提，当前内核与处理器模块均提供 16 个槽，已足够容纳 10 核 |
| 03 | 匹配 | 为 iPadOS 实时音频请求调整时间片，先保留 macOS 策略 |
| 04 | 匹配 | macOS 栈已有时钟换算，避免重复换算 |
| 05 | 匹配并纳入 | 设备内存、写合并和共享属性的候选处理，实际缓存一致性仍待验证 |
| 06 | 冲突 | 引用 7S Pro 特定性能代码，暂不移入 |
| 07 | 匹配 | X925 调度优化留到十核稳定运行以后 |
| 08 | 匹配 | 日志并发修正需先核实对应问题 |
| 09 | 匹配 | 与 iPadOS 系统路径和共享区假设有关，暂不采用 |
| 10 | 匹配 | 需要蓝牙组件提供额外函数，本阶段未链接该组件 |

从打完补丁的源码提取处理器查找和时钟换算函数，在电脑上执行 32 次处理器查找及 262,144 组时钟正反换算，覆盖 O80 的十个硬件编号。输入 38.4 MHz 是参考值，目标 24 MHz，比例 5/8。**还没有测量这台设备的实际计数器**。没有运行十核调度、功耗或稳定性测试。

配置按 16 KiB 的 XNU 页大小生成硬件描述。安卓的 4 KiB 页大小只反映安卓运行环境。转换出的苹果设备树为 15,672 字节、22 个节点、10 个处理器，重分发器步长 `0x40000`。外设分支目前只启用中断控制器，闪存和触控节点保持关闭。使用合成身份值测试解析，DarwinBoot 代码接受正常数据，能拒绝截断、尾部多余数据和未对齐窗口。

### 触控和笔

[Ultra 的公开安卓驱动](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0b426219a9a24b56c1593ebc84edb8a3f3b897b0/xiaomi-modules/touch_driver/o80/goodix_ts_core.c#L4238-L4244)和[编译配置](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0b426219a9a24b56c1593ebc84edb8a3f3b897b0/xiaomi-modules/touch_driver/o80/Kbuild#L11-L15)提示可能使用原始感应帧。安卓已经给出坐标，无法由此反推出芯片在线路上传的是坐标还是感应矩阵。原厂包内汇顶固件标识为 Berlin / 7997F，包含 20 段。两份配置编号为 `0x69236BC0` 和 `0x69236C12`，均与[旧版驱动常量](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0b426219a9a24b56c1593ebc84edb8a3f3b897b0/xiaomi-modules/touch_driver/o80/goodix_ts_core.h#L114-L115)不同。固件头旧字段会被解释为 I²C，设备树标的是 SPI9，实际采用的配置仍未知。

另可参考 [jinghu-linux 的用户态触控实现](https://github.com/ayyy7128/jinghu-linux/blob/592599bcb171bcc1840cb4dfe0aa0816c29fdad2/tools/jinghu-touchd/jinghu-touchd.c)。它给出了原始帧处理的对照路径，仍需核对本系统版本、面板和工作模式。

新写的 `drivers/Goodix` 独立模块区分芯片信息、坐标报文和原始感应帧。测试覆盖 0 至 10 点、抬手、笔事件、四个方向共 128,000 个坐标结果、65,536 个长度值、分两次读取和异常返回。未知模式拒绝读取。未选择或写入任一厂商配置，没有把原始矩阵解算成坐标，未接入 macOS 输入服务。首轮图形联调宜优先验证外接键鼠。

### 图形、无线、存储与其余外设

| 部分 | 能够复用的证据 | 需要接着做的工作 |
|---|---|---|
| Mali 图形 | 从同版包提取的显卡固件与 [7S Pro 固件清单](https://github.com/liang1228/UniXNU-violin/blob/a098e1f93b9424e20e7449a4d91c9d0248af3c5b/proprietary-files.txt)的大小和 SHA-256 一致。电脑解析 9 段，模拟映射 240 页，用 10 张页表 | [现有插件构建脚本](https://github.com/liang1228/NativeMaliMetal/blob/a353fdb9656be66bffd669381cb12099e7bcc1c0/objc/tools/build_bundle_ios27.py#L4)面向 iPadOS。macOS 还要验证内核提交、内存共享、Metal 接口和窗口合成 |
| Wi-Fi、蓝牙 | 两份 Wi-Fi 和一份蓝牙固件也与同一清单匹配。无线固件解析与模拟传输通过，蓝牙模拟自测 49/49 | 核实本机供电、复位、天线与校准，继续适配系统网络接口。没有进行真实联网 |
| UFS、系统卷 | 控制器地址与出厂描述匹配，块设备公共代码有主机测试 | [7S Pro 存储脚本](https://github.com/liang1228/UniXNU-violin/blob/a098e1f93b9424e20e7449a4d91c9d0248af3c5b/scripts/build-violin-source-storage.py#L229-L230)使用 iPadOS 输入。系统卷接口、只读挂载、Data 卷和恢复方式均待验证 |
| USB、PCIe、电源 | 公共逻辑覆盖 USB 主从、SPI9、PCIe、低电量等测试 | 仍需真机确认键鼠枚举、端口供电、传感器、温控与休眠 |
| 扬声器、音频 | [Ultra 音频定义](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/0b426219a9a24b56c1593ebc84edb8a3f3b897b0/xring-dts/O1/overlay/product/pad/pad_o80/o80_pad_audio_overlay.dtsi#L74-L80)与 [7S Pro 的实现](https://github.com/liang1228/UniXNU-xring-o1-common/blob/42939304126d8d211d0a5f234c2f0ec7cd6487be/drivers/XringAudio/XringAudioEngine.cpp#L4-L8)有功放型号及拓扑差异 | 需核实实际物料、声道、保护参数和校准。未驱动功放 |

## 测试结果怎样理解

| 已经通过 | 仍然不能证明 |
|---|---|
| 15 个固定版本、5 个子模块和 13 项移植记录的结构核对，28 个 Python 测试 | 移植记录中的 `implemented` 仅代表对应的离线工作已实现。记录通过不代表 13 项硬件可用 |
| O1 公共层的 18 个本机测试程序全部通过 | Windows 上三个程序的临时副本替换对齐内存分配调用，存储数据测试按 C++ 编译。没有在玄戒上运行这些程序 |
| 汇顶模块编出 3 个 ARM64e 目标文件，核对符号、指令和另一个 ARM64 目标的栈使用 | 另一个目标中单函数最大静态栈占用 240 字节，不能当作内核调用栈的实测上限 |
| 上游 17 份 C 文件和 1 份汇编文件编成 ARM64 固件目标文件 | 使用包中两个默认配置值，仍有 93 个外部符号需由固件环境等提供。没有链接或安装完整固件 |
| 单独的只读诊断程序可链接为 ARM64 UEFI 应用，14,336 字节，无外部导入 | 仅检查了文件结构和模拟服务，未在平板执行。该程序不能启动 macOS，也不放入源码包 |
| 176 个补丁按选定顺序应用，部分内核函数可单独编译测试 | 没有构建整个内核、安装系统、测量性能或验证启动成功率 |

## 接下来怎么推进

1. **核对独立驱动与系统输入。** 上游的[目标配置](https://github.com/UniXNU/UniXNU/blob/ef97191f9624513d043f72de91f778d8e3f4f3d3/profiles/os/macos-27.3-26C5035r/profile.toml)要求 macOS 内核接口及 iOS 27.0 的底层部署标记。汇顶的三个独立目标文件已按此配置交叉编译并逐个检查 `LC_BUILD_VERSION`。仍需适配输入服务、扩展和对应版本的系统卷。
2. **第一次实机验证只求可观察的启动交接。** 在确认设备允许的官方途径、完整备份和恢复办法，且设备所有者明确同意后，先核对运行时内存、计数器、文件卷、屏幕参数与日志出口。记录从固件、DarwinBoot 到 XNU 第一条日志的最后成功位置。若停在固件阶段，先解决该处。暂不以安装到内置闪存为目标。
3. **有内核日志以后**，依次确认单核、中断和时钟，再验证十核、持续刷新、外接键鼠、只读系统卷及系统服务。能显示桌面以后仍要单独验证 Mali 加速、触控和散热，才能评价可玩性。

见[复现步骤](reproduce.md)和[路线图](../ROADMAP.md)。`build/results.json` 只记录主机检查。内核、驱动和整板固件分别记录。未生成可刷写镜像，未在平板启动。
