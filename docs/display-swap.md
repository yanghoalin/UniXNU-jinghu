# 从帧提交到完成通知

原生内核符号检查发现 `NativeGOPPresenter` 缺少 `_native_legacy_gpu_complete`。这个回调位于同一版 [NativeLegacyDisplay.cpp](https://github.com/UniXNU/GopFramebuffer/blob/c24022f03d812b2d7637825fe3e91896d6bba100/NativeLegacyDisplay.cpp#L4052)。完整旧显示类依赖匹配的 `OriginalLegacyFramebufferABI.h`。这里验证公开函数之间的行为，未把回调单独挂到内核，也没有模拟显示硬件。

## 实际运行了什么

[提取程序](../tools/display_swap.py)核对三个源文件的摘要后，在临时目录编译以下原版函数。

- [提交与等待](https://github.com/UniXNU/GopFramebuffer/blob/c24022f03d812b2d7637825fe3e91896d6bba100/NativeGOPPresenter.cpp#L144-L251)包括 `offer`、`waitSwap`、`completeSwap`、`dropKept`、`abandonSwap` 和对外交接命令 `handoffCall`。使用同版 48 字节帧记录和 16 字节完成记录。
- 回调进入 [gpuComplete](https://github.com/UniXNU/GopFramebuffer/blob/c24022f03d812b2d7637825fe3e91896d6bba100/NativeLegacyDisplay.cpp#L2418-L2425)，通过工作循环或直接调用 [finishGpuSwap](https://github.com/UniXNU/GopFramebuffer/blob/c24022f03d812b2d7637825fe3e91896d6bba100/NativeLegacyDisplay.cpp#L3191-L3209)。测试核对进入回调时锁已释放，以及失败时是否要求下一次由处理器接管。
- [主机环境](../tests/swap_sim.h)模拟时钟、锁、工作循环、任务和映射。输入只描述 3200 × 2136 帧的形状，不传输像素。提前交还状态由测试设置。队列调度、最终帧释放和错误观察端只记录调用，没有运行窗口系统或 GPU。

## 24 次提交的账目

| 提交结果 | 数量 | 核对条件 |
|---|---:|---|
| 正常完成 | 14 | 工作循环和直接回调、普通交还和提前交还、缓存命中与淘汰、取消后的新帧 |
| 主动返回错误 | 4 | 不重复交还，记录错误并请求后续走处理器路径 |
| 主动取消 | 6 | 已取帧四次、取帧前一次、映射失败后一次。再次取消不重复通知 |

收到非零结果的 10 次中，4 次发生在已提前交还的帧上。这类帧不能再按普通成功路径结束。以上都是预先指定的场景，不能由此估计故障率。

**映射失败要单独处理。** 在[回放](../tests/swap_test.cpp)中，等待端未拿到新的帧序号，原有提交仍占用唯一位置。再次等待超时，新的提交被拒绝。通过原版取消路径清理后，新帧才能正常交接。旧序号不能完成新帧。这些检查只覆盖顺序调用，未验证多线程竞态、任务退出时机或硬件同步。

## 复现

按[环境说明](reproduce.md)取得固定版 GopFramebuffer 后运行 `python -m tools.display_swap`。Linux 可以附加 `--sanitize` 检查地址访问及未定义行为。`python check.py --full` 也会执行回放。像素本身的验证分别见[整帧暂存](frame-stage.md)和[变化区域复制](peers.md)。
