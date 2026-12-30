# Ultra 整帧暂存测试

[7S Pro 的实机记录](https://github.com/a573364948/violin-macos-8gb/blob/b9aa3e70b9d19aa767354f6d7cde890fe2406082/docs/progress-2026-12-30.md)提到横条和局部错层。作者把分段转换和最终发布分开，在 [Stage 6B](https://github.com/a573364948/violin-macos-8gb/tree/b9aa3e70b9d19aa767354f6d7cde890fe2406082/experiments/stage6b) 中给出了可复现的测试。本项目在 Windows 上复现了原版测试，再为 O80 单独实现[普通内存中的暂存与提交](../drivers/Display/jh_stage.c)。不包含上游驱动或系统文件。

## 复现

准备好[固定输入](reproduce.md)后，使用 GCC、支持 C++17 和线程的 G++，在仓库根目录执行 `python -m tools.frame_stage`。该命令使用 [GopFramebuffer 的阈值表](https://github.com/UniXNU/GopFramebuffer/blob/c24022f03d812b2d7637825fe3e91896d6bba100/NativeHalfCodes.h)，保留其原许可。

| 合成目标 | 可见像素 | 每行字节 | 检查 |
|---|---:|---:|---|
| 横屏 | 3200 × 2136 | 12,800 | 与独立参考结果逐字节一致 |
| 竖屏 | 2136 × 3200 | 8,576 | 一行容纳 2144 个像素，尾部 32 字节保持原值 |

输入为已经编码的 RGBA16F，按小端读取三个颜色通道。使用整数查表转换为不透明 BGRA8。全部 65,536 个通道位型与上游二分查表函数一致。两种布局分别提供输入帧，代码不执行旋转。每帧的紧凑中间缓冲区至少需要 27,340,800 字节，带行填充时还需额外空间。

调度函数必须等待所有工作线程结束，不得保留任务指针。四段均成功且未取消时，调用者才逐行复制可见区域。任一段缺失、重复、越界、取消、缓冲区重叠或长度不足时，目标保持原样。只允许使用普通内存，不能把显示控制器地址传给它。

## 与 7S Pro 对照

按 [7S Pro 的双线程用例](https://github.com/a573364948/violin-macos-8gb/commit/1dd1a1e62020e23905184e6e6479b27072523a4e)增加第二种调度。两名工作线程交错处理四段，或四名线程分别处理一段。两种方式分别清空暂存区后逐字节比较整帧，并逐段模拟缺失。这里没有测量真实系统调度延迟。

[对照代码](../tests/stage_test.cpp)支持可选的 `JH_COMPARE_STAGE6B`。将上述固定提交的 `experiments/stage6b` 放在仓库外，保留许可。用同一个纯 C 目标文件和 C++20 编译测试程序。在项目根目录运行以下命令，`PEER` 指向该目录。

```sh
gcc -std=c11 -O2 -c drivers/Display/jh_stage.c -o stage.o
g++ -std=c++20 -O2 -pthread -DJH_COMPARE_STAGE6B -Idrivers/Display -I"$PEER" tests/stage_test.cpp stage.o -o compare-stage
./compare-stage
```

本次横屏结果与对方代码逐字节一致。对方的最终复制函数按设计拒绝竖屏，O80 测试另外验证了竖屏。整帧暂存只保证转换未完成时不写目标。最后的逐行复制仍可能与扫描输出重叠。没有调用实际屏幕、验证垂直同步或测量帧率。旧显示组件的完成与取消路径见[独立回放](display-swap.md)，仍未接入内核。
