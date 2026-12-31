# 来源与许可范围

本项目的原创代码、测试和文档使用 [MIT 许可](LICENSE)。UniXNU-jinghu 是独立的社区研究项目，与上游团队和设备厂商没有隶属关系。

[依赖表](sources.json)给出仓库地址及精确提交。[移植评估](docs/inspection.md)标注对照代码与机型资料。测试在开发者本机取得下列输入，各自保留原许可和署名。

| 外部来源 | 用途 |
|---|---|
| [UniXNU](https://github.com/UniXNU/UniXNU) 及其子模块 | 解析板级配置、设备树、启动程序和补丁序列 |
| [玄戒 O1 公共层](https://github.com/liang1228/UniXNU-xring-o1-common) | 处理器实现、外设公共逻辑及主机测试 |
| [violin-macos-8gb](https://github.com/a573364948/violin-macos-8gb/tree/12c1f9c350c2a9bacd199ac9f0bf0e3ae329a84a) | 仅在临时目录中编译同帧分组比较与查表头文件。没有将其代码或产物纳入本项目许可或内核 |
| [NativeMaliMetal](https://github.com/liang1228/NativeMaliMetal/tree/a353fdb9656be66bffd669381cb12099e7bcc1c0)、[AppleKeyStoreState](https://github.com/UniXNU/AppleKeyStoreState/tree/f08daaacce161c5eb462c5fc29fc3aded248e1a9) | 仅用临时索引检查 Boot 140 两份补丁的输入输出。没有执行其安装工具 |
| [ayyy7128 的 Ultra 项目](https://github.com/ayyy7128/UniXNU-jinghu/blob/ca403ec3a7b808e993f474332539dc1958875a9a/LICENSE) | Boot 140 的显示补丁、刷新与触控源码、分区头文件和原测试按固定版本获取。仓库许可为 BSD-2-Clause-Patent，逐文件许可仍按原声明。这里不分发其二进制或设备数据 |
| [sheng 的显示接口描述](https://github.com/UniXNU/UniXNU-sheng/blob/57c106525f340cb869d4f6f98501bc7a1fcbc054/scripts/legacy-display-26C5035r.json) | 原生成器只运行到头文件写入为止。生成件在临时目录使用，不纳入本项目的 MIT 源码 |
| [Mu-XringO1](https://github.com/ayyy7128/Mu-XringO1)、[Project Mu](https://github.com/microsoft/mu_basecore) 与 [libfdt](https://github.com/devicetree-org/pylibfdt) | 固件接口、内存模型、显示与设备树解析。测试通过头文件引用 O1DynamicRam.h，其原许可为 BSD-2-Clause-Patent |
| [sheng](https://github.com/UniXNU/UniXNU-sheng)、[violin](https://github.com/liang1228/UniXNU-violin) 和 [uefi-violin](https://github.com/liang1228/uefi-violin) | 同系统配置、补丁与交接协议的对照 |
| [XNU](https://github.com/apple-oss-distributions/xnu)、相关开源组件与 [corecrypto-2023](https://github.com/ONLYA/corecrypto-2023) | 仅作本地输入，按各仓库和源文件的许可使用。构建目录可含上游源码片段和生成的补丁 |
| [小米公开内核](https://github.com/MiCode/Xiaomi_Kernel_OpenSource) 与 [jinghu-linux](https://github.com/ayyy7128/jinghu-linux) | 对照触控与硬件信息 |

[固件索引](proprietary-files.txt)只描述输入。小米固件、苹果系统、开发套件和其他专有材料均由使用者从有权使用的来源自行取得。仓库只提供元数据、测试数据和处理工具。请勿提交原始固件、设备转储、生成的第三方源码或构建产物。
