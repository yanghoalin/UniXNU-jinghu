# 复现主机检查

内核链接、DarwinBoot 解析与独立固件卷在[第二阶段](bringup.md)分开复现。完整固件和内核的验收细节见[第三阶段](kernel-results.md)。这里的 `--full` 只覆盖主机检查。

首次运行请先按下文准备依赖。在项目根目录用 PowerShell 运行。下面三条命令各自独立，后一种包含前面的检查。

```powershell
python -X utf8 check.py
python -X utf8 check.py --cross
python -X utf8 check.py --full
```

| 模式 | 检查范围 | 输入边界 |
|---|---|---|
| 默认 | 版本、配置、设备树、启动接口、显示、触控、芯片公共层、内核补丁及函数测试 | 仓库和随包摘要，不读取实际固件 |
| `--cross` | 增加触控目标文件、独立 UEFI 诊断程序和上游固件对象的交叉编译 | 不链接完整 UniXNU 或 XNU |
| `--full` | 增加原厂文件核验、设备树合并、原厂数据回放 | 本机使用 `../jinghu-work/ota/cache` 已缓存的同版更新包片段 |

每次先把 `build/results.json` 标为未完成，全部成功后才写入 `status = passed`。选择一种模式运行会替换上一次的这份记录。其他临时文件留在 `build/`。如需分享，仅分享经过检查的源文件与结果摘要，构建目录可能含电脑路径、厂商固件、临时补丁和可执行文件。`build/jinghu-probe.efi` 是实验诊断程序，未在硬件上运行。

## 准备依赖

源码保存在项目旁的 ../jinghu-work/repos。可选环境变量 JINGHU_ASSETS 可指向已准备好的本地工具和固件缓存根目录，替代下文的 ../jinghu-work 下的 pkgs、ota 和 toolbin 三处。请只使用可信工作目录。

本次使用 Windows x64、Python 3.13.5、Git 2.54、TDM GCC/G++ 10.3 和设备树编译器 dtc 1.8.1。至少需要 Python 3.11 提供 `tomllib`。仅在上面列出的环境完成验证。建议放在短路径，例如 `D:\PadLab\UniXNU-jinghu`，给相邻目录留出空间。

1. 解压后进入 `UniXNU-jinghu`，让 `git`、`gcc`、`g++`、`dtc` 在命令搜索路径中可用。[整帧测试](frame-stage.md)需要 G++ 支持 C++17 和多线程。也可把 dtc 和依赖放到 `../jinghu-work/toolbin`。
2. 运行 `python -X utf8 tools/sources.py` 可联网获取 15 个指定版本和 5 个子模块，存入 `../jinghu-work/repos`。遇到版本不符或受跟踪文件被修改时停止，保留已有内容。`check.py` 只检查本地文件。源码目录需可信，部分测试会导入上游脚本并编译运行本机程序。
3. 默认检查不需要 Zig 和小米固件。执行交叉编译或完整检查时，可运行 `python -m pip install --target ../jinghu-work/pkgs -r requirements-full.txt`。该命令会联网。也可使用本机已就绪的相同版本。脚本优先选择 `../jinghu-work/pkgs/ziglang/zig.exe` 与配套头文件。
4. 完整检查还需要同架构的 `libfdt` 动态库，默认文件为 `../jinghu-work/toolbin/libfdt-1.dll`，可用 `--libfdt` 指定。原厂包有两种主要输入方式，任选其一即可。

**使用本地完整更新包**　只接受与 `target.toml` 记录相符的 `OS4.0.6.0.XOXCNXM` 全量包。命令只读取所需字节段。

```powershell
python -X utf8 check.py --full --ota 'D:\PadLab\jinghu-ota_full-OS4.0.6.0.XOXCNXM-user-17.0-edf6d4521a.zip'
```

**可选的分段下载**　只有显式运行第一条命令才请求小米下载服务器。工具读取 `fixtures/ranges.json` 指定的 70 段，逐段检查范围、长度和 SHA-256。缺少分段响应或校验不一致就停止。若已有有效缓存，直接复用。下载端可用性取决于小米服务器。

```powershell
python -X utf8 -m tools.fetch_ota
python -X utf8 check.py --full
```

实际回放只用到 16,179,872 字节，重建的两份分区文件与七份小文件共 129,133,494 字节，另有编译缓存。也可显式用 `--ota` 指定同格式缓存目录。若没有缓存目录且未传 `--ota`，完整检查会在 `../jinghu-work/ota` 查找已重建的九份文件，此时结果没有 `ota` 项，不能算重新核对过更新包操作。上述模式均未验证整个更新包及其签名。

## 代码入口

| 位置 | 职责 |
|---|---|
| `board.toml`、`configs/`、`dts/` | Ultra 的实验配置，保留 `example = true`，不填写真实分区坐标 |
| `tools/sources.py`、`tools/integration.py` | 版本检查、同一系统下的三机型配置比较、预检查 |
| `tools/ota.py`、`tools/erofs.py`、`tools/stock.py` | 本地更新包片段、只读文件提取、设备树合并 |
| `tools/board.py`、`tools/loader.py`、`tools/allocation.py` | 测试内存窗口、苹果设备树、DarwinBoot 解析与模拟分配 |
| `tools/ram_publish.py`、`tools/ram_review.py` | 同一头文件的交接记录、默认值与设备树固定保留区对照 |
| `tools/linked_copy.py`、`tools/driver_objects.py` | 复制链接产物到主机缓冲区，分别检查启动参数和独立驱动目标文件 |
| `firmware/edk/board_inspect.py`、`firmware/edk/board_route.py` | 整板固件读回、驱动清单与存储协议编号 |
| `tools/handoff.py`、`tools/discovery.py`、`tools/display.py` | 固件接口、模拟卷的配置读取、命令模式刷新 |
| `firmware/probe.c` | 固件内存表、设备树和屏幕参数的独立只读诊断程序 |
| `drivers/Goodix/`、`tools/goodix.py` | 汇顶信息与报文解析，区分原始帧和坐标帧，不自动选择模式 |
| `tools/patches.py`、`tools/stage_os.py`、`tools/kernel_logic.py` | 在临时 Git 索引验证补丁并测试选取的处理器和时钟函数 |
| `tools/native.py`、`tests/`、`tools/cross.py` | 本机回放、边界测试、部分交叉编译 |

仓库不包含上游仓库、苹果系统、原厂二进制文件、可刷写镜像或启动程序。上游代码和固件各自适用原有许可。
