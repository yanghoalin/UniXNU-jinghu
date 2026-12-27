# UniXNU-jinghu

**小米 Pad 7 Ultra 原生 macOS 移植研究** · 玄戒 O1 · `jinghu` / O80 · 国行 12 GB + 512 GB

> **目前仅通过电脑端验证，尚无真机启动记录。** XNU 尚未完成链接，仓库不提供安装包或刷机镜像。`board.toml` 保留 `example = true`。所有复现步骤均无需连接平板。
>
> Experimental native macOS port for Xiaomi Pad 7 Ultra. Host tests only. No bootable image. Independent community project.

目标是在 Ultra 上原生引导 XNU。当前以 [UniXNU](https://github.com/UniXNU/UniXNU) 的 `macos-27.3-26C5035r` 配置为基线，对照 [Pad 6S Pro](https://github.com/UniXNU/UniXNU-sheng)、[Pad 7S Pro](https://github.com/liang1228/UniXNU-violin)、[玄戒 O1 公共层](https://github.com/liang1228/UniXNU-xring-o1-common) 和 [Mu-XringO1](https://github.com/ayyy7128/Mu-XringO1)。[移植评估](docs/inspection.md)逐项说明哪些可以复用、哪些需要板级实现。

## 用一个实验开始

只需 Python 3.11 或更新版本、Git、GCC 和设备树编译器 `dtc`。进入仓库后，第一条 Python 命令联网获取固定版本的 Mu 源码，第二条在电脑上编译原版内存解析器并测试十组**合成**设备树。无需苹果系统文件或小米固件。

```sh
git clone https://github.com/yanghoalin/UniXNU-jinghu.git
cd UniXNU-jinghu
python -X utf8 tools/sources.py --ram-only
python -X utf8 -m tools.ram
```

观察输出中 `12-gib` 与 `cuts-test-window` 的 `end_exclusive`。两组容量相同，后者的一处保留区将可用上界降到 `0x1e8000000`，低于离线窗口末端 128 MiB。`live_map_verified` 保持 `false`。同版原厂静态设备树只描述 8 GiB，真实的可用范围还需要启动时的内存表确认。

## 当前进度

| 方向 | 可重复的结果 | 仍缺的证据 |
|---|---|---|
| 板级配置 | 5 个组件通过输入预检，176 个 XNU 补丁能依次应用 | 内核与所选驱动的完整编译、链接 |
| 固件与内存 | 模拟卷读取、内存盘交接、分配器与动态内存解析测试 | 实际可读文件卷、最终设备树、固件描述符 |
| 处理器与中断 | 苹果设备树有 10 个处理器节点。单独测试了处理器查找和时钟换算 | 第一条内核日志、实际计数器频率、多核启动 |
| 显示与输入 | 测试命令模式刷新逻辑与汇顶报文解析 | 持续刷新、实际报文模式、系统输入服务 |
| 存储、图形及网络 | 18 个公共层主机程序通过。同版包的四份固件与 7S Pro 清单一致 | 真实存储访问、图形加速、无线连接及功耗 |

[完整复现方法](docs/reproduce.md) · [路线图](ROADMAP.md) · [移植记录](porting.toml) · [贡献指南](CONTRIBUTING.md)

`python -X utf8 tools/sources.py` 准备所有固定依赖。随后运行 `python -X utf8 check.py`。可选的 `--cross` 与 `--full` 分别增加交叉编译和同版本原厂文件核验。当前完整验证环境是 Windows x64。持续集成只覆盖移植记录与合成内存测试。

## 许可与来源

项目原创部分采用 [MIT 许可](LICENSE)。[第三方来源](THIRD_PARTY.md)各自保留原许可。仓库提供[固件清单](proprietary-files.txt)，不分发专有固件、苹果系统或设备转储。
