# UniXNU-jinghu

**小米 Pad 7 Ultra 原生 macOS 移植研究** · 玄戒 O1 · `jinghu` / O80 · 国行 12 GB + 512 GB

> **本项目尚未在真机上启动 macOS。** 已链接原生 ARM64e 内核，并独立构建 4 MiB 的 O80 整板 UEFI 固件。两项结果见[验收记录](docs/kernel-results.md)。仓库不提供安装包或刷机镜像。`board.toml` 保留 `example = true`。这里的主机验证无需连接平板。
>
> Experimental native macOS port for Xiaomi Pad 7 Ultra. Host tests only. No bootable image. Independent community project.

目标是在 Ultra 上原生引导 XNU。当前以 [UniXNU](https://github.com/UniXNU/UniXNU) 的 `macos-27.3-26C5035r` 配置为基线，对照 [Pad 6S Pro](https://github.com/UniXNU/UniXNU-sheng)、[Pad 7S Pro](https://github.com/liang1228/UniXNU-violin)、[玄戒 O1 公共层](https://github.com/liang1228/UniXNU-xring-o1-common) 和 [Mu-XringO1](https://github.com/ayyy7128/Mu-XringO1)。[移植评估](docs/inspection.md)逐项说明哪些可以复用、哪些需要板级实现。

## 同机型已经有公开移植

[ayyy7128 的同名项目](https://github.com/ayyy7128/UniXNU-jinghu/blob/ca403ec3a7b808e993f474332539dc1958875a9a/README.md)报告其 12 GB Ultra 已在 Boot 140 进入 macOS 27.3 桌面。我们按相同的 `26C5035r` 版本做[独立复核](docs/boot140.md)。分区和内存布局必须针对具体设备核对。本仓库验证过原始驱动对象及合成输入，尚未复现其整机启动。

目前可以直接参与的工作包括核对双内存区补丁的最终文件、用 [28 KiB 合成数据运行原分区测试](docs/storage.md)，以及[比对完整触控帧](docs/thp.md)。这些任务均不需要连接设备。

## 用一个实验开始

已有源码的开发者可以运行 `python -m tools.firmware_events`，复核[定时刷新、退出通知和内存表重试](docs/firmware-events.md)。

想和其他开发者一起复核时，先看[跨项目对照](docs/peers.md)。除 Boot 140 外，我们还用合成输入交叉测试了 WHR 的 O80 内存与显示代码、PaeoniaOS 的触控解码器和 7S Pro 的同帧分组转换。

如果你有另一种容量的 Ultra，欢迎先做 [12 GB 与 16 GB 内存对照](docs/ram-sample.md)。基础报告只需 Python 和安卓能读到的几个数值。支持跳过未开放的字段，不要求解锁、Root 或传原始文件。

只需 Python 3.11 或更新版本、Git、GCC 和设备树编译器 `dtc`。进入仓库后，第一条 Python 命令联网获取固定版本的 Mu 源码，第二条在电脑上编译原版内存解析器并测试十组**合成**设备树。无需苹果系统文件或小米固件。

```sh
git clone https://github.com/yanghoalin/UniXNU-jinghu.git
cd UniXNU-jinghu
python -X utf8 tools/sources.py --ram-only
python -X utf8 -m tools.ram
```

观察输出中 `12-gib` 与 `cuts-test-window` 的 `end_exclusive`。两组容量相同，后者的一处保留区将可用上界降到 `0x1e8000000`，低于离线窗口末端 128 MiB。`live_map_verified` 保持 `false`。同版原厂静态设备树只描述 8 GiB，真实的可用范围还需要启动时的内存表确认。

另有 [10 组内存对照](docs/ram-review.md)。比较同一份合成设备树在 Mu 和板级诊断程序中的结果，包括跨边界、多个地址元组、保留表和动态内存请求。

`tools.ram` 还用主机缓冲区模拟 10 次内存交接。已有交接记录和解析失败后的默认值都可能返回 12 GiB。仅看容量不能分辨来源，详见[调用链对照](docs/ram-review.md)。

## 当前进度

| 方向 | 可重复的结果 | 仍缺的证据 |
|---|---|---|
| 内核 | 默认 174 个补丁、五个基础归档。可选的 [175 项构建](docs/boot140.md)加入三处内存属性改动。已用 DarwinBoot 离线核对 10 个内核段、启动参数和设备树 | 驱动注册、扩展预链接、首条内核日志和根卷挂载 |
| 固件与内存 | 整板固件读回 47 个文件，逐字节比对 10 个指定模块，核对早期列表及存储接口 | 真机调度、可读文件卷、最终设备树及固件内存表 |
| 处理器与中断 | 苹果设备树有 10 个处理器节点。单独测试了处理器查找和时钟换算 | 第一条内核日志、实际计数器频率、多核启动 |
| 显示与输入 | [横竖屏整帧暂存](docs/frame-stage.md)、[局部复制](docs/peers.md)、[原始矩阵触控对照](docs/thp.md)和坐标报文解析 | 实际刷新和完成通知、控制器输出模式、系统输入服务 |
| [驱动核对](docs/kernel-results.md) | XringUfsBlock 的 347 个必需导入名都有定义。[临时设备树](docs/storage.md)可找到控制器。原始提交器缺的完成回调由独立显示对象提供 | 存储类注册、帧缓冲接口、真实硬件交接与持续刷新 |
| 存储、图形及网络 | 18 个公共层主机程序通过。同版包的四份固件与 7S Pro 清单一致 | 真实存储访问、图形加速、无线连接及功耗 |

[完整复现方法](docs/reproduce.md) · [路线图](ROADMAP.md) · [移植记录](porting.toml) · [贡献指南](CONTRIBUTING.md)

`python -X utf8 tools/sources.py` 准备主机检查依赖。随后运行 `python -X utf8 check.py`。可选的 `--cross` 与 `--full` 分别增加交叉编译和同版本原厂文件核验。完整主机验证使用 Windows x64。独立的[内核和固件构建](docs/bringup.md)分别使用 macOS 和 Linux。

## 许可与来源

项目原创部分采用 [MIT 许可](LICENSE)。[第三方来源](THIRD_PARTY.md)各自保留原许可。仓库提供[固件清单](proprietary-files.txt)，不分发专有固件、苹果系统或设备转储。
