# 12 GB 与 16 GB 的内存对照

**详细区间仅供本地核对**。根据 [ericzhi 的建议](https://github.com/yanghoalin/UniXNU-jinghu/issues/1#issuecomment-8222028405)，用同版合并后的原厂设备树生成单独的静态报告。只想分享容量时请继续使用下方的简表。

```sh
python -m tools.ram_detail --factory-dtb build/merged-o80.dtb --sku 12+512 --build OS4.0.6.0.XOXCNXM --out build/static-local.json
```

容量和版本由操作者填写。需要固定版 Mu 源码及下文的原厂树编译环境。输出包含合并文件摘要、根节点单元宽度、按字节计的十六进制左闭右开区间、启用的保留区与动态池、独立的头部保留表和 Mu 解析结果。跳过禁用节点，不导出节点名。这个文件含物理地址，请先在本地核对。它不能作为安卓运行时或 EFI 报告，也不能传给简表比较命令。

12 GB 样本合并文件的 SHA-256 为 `a1baa4001a2828c474ad66d37a53d1a3b7aeb8d30031dec68650a16a9050e77f`。按有效区间和动态池逐条计数，24 条带 `no-map`、9 条带 `reusable`、3 条均未设置。Mu 读出总量 8 GiB、第二段 4 GiB、终点 `0x1ffffe000`。这份静态文件无法解释其余容量如何交接。

优先回答一个问题。相同系统版本下，两台平板的原厂设备树、安卓运行时设备树和系统可见内存，分别能看到多少？三个来源分开记，EFI 最终内存表仍需另测。

感谢 [a573364948 提出 16 GB 机型对照](https://github.com/yanghoalin/UniXNU-jinghu/issues/1#issuecomment-8220922672)。目前只有一份 [12 GB + 512 GB 记录](../fixtures/ram-12-512.json)。这份记录来自此前的安卓只读观察和同版本原厂包，二者没有在同一次启动中采集。

| 来源 | 12 GB + 512 GB | 16 GB + 1 TB 希望补充的字段 |
|---|---|---|
| 设置里的完整版本 | `OS4.0.6.0.XOXCNXM` | 按本机填写，保留末尾版本代码 |
| 安卓 `MemTotal` | 11,837,944 KiB | 原始数字，保留 KiB 单位 |
| 安卓页大小 | 4,096 字节 | `getconf PAGE_SIZE` 的结果 |
| 安卓 `/memory@0/reg` | 未取得 | 可读时提供每段字节数，不能读就留空 |
| 合并后的原厂 O80 设备树 | 3 + 4 + 1 GiB。26 个显式区间，0 个头部保留项，10 个动态池 | 可选。用同版原厂数据运行工具 |
| EFI 内存表 | 未取得 | 本轮不采集 |

## 最简单的参与方式

直接在讨论中写清容量、系统版本、`MemTotal` 和页大小即可。不需要解锁或 Root。已经有可用安卓调试连接时，可在电脑上分开读取下列两项。只摘出第一项的 `MemTotal` 行及第二项的数字，不上传完整输出。没有现成连接时可以跳过。

```sh
adb shell grep MemTotal /proc/meminfo
adb shell getconf PAGE_SIZE
```

有 Python 3.11 或更新版本时，可从仓库根目录生成小报告。把示例里的容量、版本和数字换成本机的值。16 GB + 1 TB 对应 `--sku 16+1024`。不确定的项连同参数名一起省略。文件已存在时命令会退出，另选新文件名即可。

```sh
python -m tools.ram_sample --sku 12+512 --build OS4.0.6.0.XOXCNXM --memtotal-kib 11837944 --page-bytes 4096 --out sample.json
python -m tools.ram_sample --compare sample.json
```

`memtotal_delta_kib` 按新样本减去 12 GB 参考值计算。`null` 表示未取得或不能比较。即使版本不同也可报告原值，工具只在版本一致且两边均有数据时比较原厂统计字段。`same_factory_fields` 仅比较各段大小和保留项数量，无法判断完整设备树是否相同。

## 手头已经有本地文件时

- `--android-reg 文件` 只接受从安卓运行时 `/memory@0/reg` 读取的二进制属性，前提是地址与长度各为两个大端单元。解析后只保留各段长度。该属性不一定覆盖全部内存节点。权限受限时省略，不需要设法获取权限。
- `--factory-dtb 文件` 只用于与所填版本对应、已合并板级覆盖的 O80 原厂设备树，需要同时填写 `--build`。Linux 需要 GCC 和 libfdt 开发包，Windows 使用[完整检查](reproduce.md)所需的固定源码及 GCC。`fixed` 包含头部保留区，`header_subset` 不再累加。动态池的实际落点未知。
- 工具检查结构和设备兼容字段，不能鉴定文件来源。合成文件仅供本地测试，请勿用作实机记录。`tools.ram` 生成的 `16-gib.dtb` 也是合成样本。

提交前打开小报告自行核对。仅分享数值摘要。不要上传原始设备树、二进制属性、完整日志、账号、设备编号或真实分区信息。工具不连接设备，不上传数据，也不会从内存总量推导可用物理地址。
