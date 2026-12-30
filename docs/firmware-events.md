# 刷新、固件退出和重试

[7S Pro 的新测试](https://github.com/a573364948/violin-macos-8gb/commit/18635b6d8b863a5f16cf7da2f9cfc6a50dd644a1)提供了三个优先级对照。双方使用相同的 [Mu Basecore](https://github.com/microsoft/mu_basecore/tree/cfb93724a06ff86ff5ba971413368a7809ee42a5/MdeModulePkg/Core/Dxe/Event)。本项目另外编译了原版事件队列、定时器、锁操作和 [O1 显示回调](https://github.com/ayyy7128/Mu-XringO1/blob/d2056215c99dee6fc2facd9a0a2dd2490889603b/Silicon/Xring/O1Pkg/Drivers/O1GopDxe/O1GopDxe.c)。这份显示驱动和[整板构建采用的版本](https://github.com/ayyy7128/Mu-XringO1/blob/f78cd0e96519a599ee89d1ab2446c45d2c2d318d/Silicon/Xring/O1Pkg/Drivers/O1GopDxe/O1GopDxe.c)逐字节相同。

## 五组队列测试

[回放程序](../tests/event_gop.c)用合成时钟触发事件。到期前一个计时单位不能提交。中断返回时，只有优先级高于被打断任务的通知能立刻分派。表中“提交”为模拟显示寄存器上的提交次数。

| 被打断任务 | 检查定时器 | 返回时提交 | 回到应用优先级后的累计提交 |
|---|---:|---:|---:|
| 应用 4 | 1 | 1 | 1 |
| 回调 8 | 1 | 0 | 1 |
| 通知 16 | 1 | 0 | 1 |

另两组让三次周期到期都发生在通知优先级。三次到期检查只留下一个待处理的刷新事件。正常降低优先级时提交一次。如果同时排入退出通知，优先级 16 的退出回调先取消定时器并关闭命令模式，之后优先级 8 的回调仍被分派，但显示寄存器读写次数为零。此处故意构造队列顺序，未假定实机恰好采用这种时序。

## 九组退出重试

[另一个测试](../tests/exit_retry.h)从 [DarwinBoot](https://github.com/UniXNU/DarwinBoot/blob/28bf7aead2e1aa5db8433c58db5d3c9bad8bc71d/DarwinBootPkg/Driver/DarwinBoot.c#L1409)取出重试判断，保留取表、退出服务以及错误分支。省略表内容生成，成功分支在准备交接时停止，死循环用测试结果代替。固件侧保留 [CoreExitBootServices](https://github.com/microsoft/mu_basecore/blob/cfb93724a06ff86ff5ba971413368a7809ee42a5/MdeModulePkg/Core/Dxe/DxeMain/DxeMain.c#L778)到退出通知为止的部分。内存表、时钟停用动作、终止内存表的结果、事件登记和中断控制由主机模拟。

| 合成条件 | 取表次数 | 尝试退出次数 | 结果 |
|---|---:|---:|---|
| 首次有效 | 1 | 1 | 到达交接边界 |
| 首次标识过期 | 2 | 2 | 换新标识后到达边界 |
| 前两次过期 | 3 | 3 | 换新标识后到达边界 |
| 连续三次过期 | 3 | 3 | 停止 |
| 固件返回设备错误 | 1 | 1 | 停止 |
| 首次读表失败 | 1 | 0 | 进入首次错误路径 |
| 标识过期后再次读表失败 | 2 | 1 | 停止 |
| 前两次标识过期，第三次读表失败 | 3 | 2 | 停止 |
| 首次标识过期，第二次返回设备错误 | 2 | 2 | 停止 |

每次尝试都核对最新标识。只要尝试退出，退出前通知就发一次。终止内存表失败时只发失败通知，成功时才发退出通知。停止平台时钟与取消显示事件是两步不同的操作。没有执行内核、测量真实超时或验证固件退出后的持续刷新。

## 复现

按[环境说明](reproduce.md)取得固定的 Mu、EDK II、UniXNU 和 DarwinBoot 后执行 `python -m tools.firmware_events`，也可使用 `python check.py --full`。源文件只在本地生成测试片段，见[提取程序](../tools/firmware_events.py)。
