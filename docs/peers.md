# 多个项目如何用同一组样本复核 Ultra

2026 年 12 月 31 日核对。[同机型 Boot 140](boot140.md) 已公开。下文给出可复现的主机测试和对方的自述。我们没有在本机启动 XNU。

## 对照来源

| 项目 | 这次用到的材料 | 可以共同验证的问题 |
|---|---|---|
| [ayyy7128 / UniXNU-jinghu](https://github.com/ayyy7128/UniXNU-jinghu/blob/ca403ec3a7b808e993f474332539dc1958875a9a/README.md) | 同机型、同系统构建号。复核了 5 份依赖补丁、内核补丁清单、显示与触控代码和分区测试 | [双内存区差异](boot140.md)、[整帧校验](thp.md)、[无真实分区样本的回放](storage.md) |
| [WHR6666-creater / pad7ultra2macos27.3](https://github.com/WHR6666-creater/pad7ultra2macos27.3/tree/805ef8ca22bd5f60da5438612a958757929d7eb0) | 16 GB 主配置、12 GB 回归、`O80Capacity.c`、`O80Blit.c` | 哪些保留区会使交接记录失效，横竖屏如何只复制变化区域 |
| [PaeoniaOS 的 Ultra 移植](https://github.com/wfqefwqf/paeoniaos-xiaomi-jinghu-port/tree/29aa8e332a3b753a55ea691ae45366e0c640d3fc/early-bringup/touch-thp) | 基于 [jinghu-linux](https://github.com/ayyy7128/jinghu-linux) 的 GT7997F 触控解码器和重新校准记录 | 相同输入下，整数解码的坐标、按下与抬起时序是否一致 |
| [7S Pro 8 GB 实验](https://github.com/a573364948/violin-macos-8gb/tree/b9aa3e70b9d19aa767354f6d7cde890fe2406082/experiments/stage6b) | [四段完成后才提交](frame-stage.md)的独立参照 | 转换失败时目标是否保持原状，重叠矩形是否重复写入 |

WHR 的[构建记录](https://github.com/WHR6666-creater/pad7ultra2macos27.3/blob/805ef8ca22bd5f60da5438612a958757929d7eb0/docs/bringup.md)面向 `26C62`。本仓库固定 `26C5035r`。两边未互换内核、系统卷、接口文件或扩展。PaeoniaOS 的实机记录属于另一套系统，7S Pro 的桌面记录属于另一款设备。

[wenjinliuu 的 Linux 离线构建记录](https://github.com/wenjinliuu/Xiaomi-Pad-7-Ultra-OS/tree/a52654dd729b2db812ef75081266db1ba7b67425)已封存，可供复建时参考。[Iristar16 的 XRING 研究](https://github.com/Iristar16/UniXNU-XRING/tree/b833af5f92a52ff4ed3e51a0f513171d0ffd82ad)还在分析分散内存布局与早期映射。这里只引用这两份研究，没有导入其代码。

## 7S Pro 的同帧分组转换

[a573364948 的最新回复](https://github.com/yanghoalin/UniXNU-jinghu/issues/1#issuecomment-8247308428)区分了两台设备。作者称 7S Pro 上能进入 Finder，拖窗实验七组中三组满足运动条件，尚无完整验收通过的组。其 16 GB Ultra 仍锁定。后续 [6X 的离屏计时对照](https://github.com/a573364948/violin-macos-8gb/commit/980c9b2a45c6ee64c6fbc59ad91a8ff552026ebf)使用合成记录。

`python -m tools.violin_replay --fetch` 从 [6J 的固定版本](https://github.com/a573364948/violin-macos-8gb/blob/12c1f9c350c2a9bacd199ac9f0bf0e3ae329a84a/ci/blocks6i.hpp)临时读取 6I 算法和三个头文件。没有引入板级驱动。两种横竖屏尺寸、四种图案、三种分组长度共 24 次整帧对照。逐字节检查 BGRA 输出、间隔填充、未对齐输入、保护区和原图。两套转换查表的 65,536 个值也一致。

每组 16 像素完全相同时，横屏每帧计算 427,200 次颜色，竖屏计算 451,200 次。竖屏每行尾部有 8 个像素逐一处理。若每四个像素的最后一个只改透明度最高位，即使最终颜色相同也会逐像素计算。每幅图仍要写出 6,835,200 个像素。该实验衡量计算次数，不能由此推断帧率。它和下文只处理变化区域的策略可以独立测试。

## 在电脑上复核

Linux 需要 Python 3.11 或更新版本、Git、GCC、dtc 和 libfdt 开发文件。Windows 先按[完整环境](reproduce.md)取得固定的 EDK II 参考源码。以下两条命令在仓库根目录执行，网络访问限于获取固定的公开源码。

```sh
python tools/sources.py --ram-only
python -m tools.interop --fetch --out comparison.json
```

再次运行可省略 `--fetch`。`--out` 只创建新文件，也可以省略。Linux 可加 `--sanitize` 检查越界和未定义行为。程序只编译[清单](../tools/peer_inputs.py)中核对过版本和内容摘要的外部文件。WHR 的两个模块与触控参考头文件保留各自的 MIT 许可，分别见 [WHR 许可](https://github.com/WHR6666-creater/pad7ultra2macos27.3/blob/805ef8ca22bd5f60da5438612a958757929d7eb0/LICENSE)和[触控文件声明](https://github.com/wfqefwqf/paeoniaos-xiaomi-jinghu-port/blob/29aa8e332a3b753a55ea691ae45366e0c640d3fc/early-bringup/touch-thp/src/jinghu_thp_decode.h)。仓库不重新分发第三方源码或链接产物。

## 17 组内存样本

[生成器](../tools/peer_ram.py)为每组输入生成一棵树。固定版本的 Mu 读取总量、主区大小和上界。随后将同一棵树、解析器读数和合成规格交给[比较程序](../tests/peer_capacity.c)。它把设备树头部保留项也算作固定保留区，模拟构造 32 字节的交接记录。真实系统中的来源、新鲜度、是否回退必须另行核实。所有上界都不包含终点。

| 场景 | Mu 上界 | 本项目扣除固定保留区后的上界 | WHR 结果 |
|---|---|---|---|
| 3 + 8 + 1 GiB 和五种 16 GiB 分布 | 随主区长度变化 | 与 Mu 一致 | 6 组都接受，另核对 16 KiB 对齐和排除的高区 |
| 8 GiB 声明搭配 12 GiB 标签 | `0x1ffffe000` | 同左 | 拒绝容量不符 |
| 33 个保留区，第 33 项更早 | `0x2f0000000` | `0x180000000` | 超过 32 项输入上限，调换顺序仍拒绝 |
| 一个节点的第 9 段更早 | `0x2f0000000` | `0x180000000` | 交接记录不一致 |
| 保留项只在头部 | `0x2ffffe000` | `0x180000000` | 交接记录不一致 |
| 保留区跨过主区起点 | `0x2ffffe000` | 无可用前缀 | 拒绝 |
| 动态池尚未落位 | `0x2ffffe000` | 只有固定区估算 | 缺少池已定位的证据，拒绝 |

其余四种边界输入通过。保留项数量和顺序的用例来自 [ericzhi 的反馈](https://github.com/yanghoalin/UniXNU-jinghu/issues/1#issuecomment-8200266312)。可把三个失败输入与各自的对照组一起用于回归，不要把被拒绝的交接记录改成可分配内存。真实容量对照见[单独的采样说明](ram-sample.md)。

## 其他开发者如何复用这 17 组输入

只需 Python 3.11 或更高版本，在仓库根目录运行 `python -m tools.peer_vectors --out jinghu-ram-v1.zip`。这个步骤不联网，也不读取平板。压缩包只包含 17 个合成的设备树源文件、预期值清单和许可，已有同名文件时停止。

`manifest.json` 中的 `expected` 按文件名去掉 `.dts` 后索引。先比对每个输入的 SHA-256，再用 `dtc -I dts -O dtb -o header.dtb dts/header.dts` 这样的命令生成测试输入。`sku_gib` 是模拟商品规格。`mu`、`local_fixed_prefix` 和 `peer_4k`、`peer_16k` 都是以字节为单位的排他上界，`high_excluded` 是排除的字节数。`null` 代表没有可用结果。`peer` 的拒绝原因由[比较程序](../tests/peer_capacity.c)给出。

实际运行对照程序时，`python -m tools.interop --out report.json` 会逐项核对清单与实测输出，包括传给编译器的源文件摘要。`report.json` 的 `memory` 字段可直接与 `expected` 对照。如果有差异，反馈用例名、源码提交号、结果和工具版本就够了。请勿附上真机内存转储或身份信息。

## 局部写入和触控

12 月 30 日又复核了 7S Pro 的[双线程与四线程显示测试](https://github.com/a573364948/violin-macos-8gb/commit/1dd1a1e62020e23905184e6e6479b27072523a4e)。在相同版本的 Mu 上，进一步验证了[事件排队、退出次序和内存表重试](firmware-events.md)。

[适配器](../drivers/Display/jh_damage.c)在调度前保存一次矩形快照。仅当目标、方向、行距、显示周期及上一帧标记一致，并且调用方声明变化记录完整时，才允许按变化区域转换。四个分段分别按行裁去重复覆盖，全部成功后才交给 WHR 的原版复制函数。两端的工作量分别计数。源、暂存和目标是互不重叠的普通内存。

| 横竖屏合成用例 | 旧版转换像素 | 现在转换像素 | 最后写入字节 |
|---|---:|---:|---:|
| 首帧 | 6,835,200 | 6,835,200 | 27,340,800 |
| 两个重叠矩形、一个重复矩形和右下角像素 | 6,835,200 | 2,401 | 9,604 |
| 同一内容标记且变化列表为空 | 6,835,200 | 0 | 0 |

[对照测试](../tests/peer_display.c)先给暂存区填入哨兵值，再逐字节比对显示结果与行尾填充。另查 32 个反向排列的单列矩形，保留其中的空隙并去掉重复项。缺少历史、切换缓冲区、变化记录不全、强制重绘或新标记没有对应矩形时都重新转换全帧。缺少任一分段、矩形越界或提交过期时不会更新目标或历史。两种线程数的跨段测试见[整帧暂存测试](frame-stage.md)。

调用方在旋转、色彩转换规则变化、恢复或复用缓冲区后必须更新周期编号。局部转换后，暂存区未覆盖的内容不能当作完整画面使用。没有测量面板刷新率或实际带宽。另见[完成通知与取消回放](display-swap.md)。

[触控对照](thp.md)覆盖 229 帧。这里只比较算法结果，没有执行外部项目中读写硬件的工作线程，也没有接触实际输入。
