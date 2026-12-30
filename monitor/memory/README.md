# 固定开发数据暂存（仅离线）

上层先提供 `BetterM1::Memory`，再 `add_subdirectory(monitor/memory)` 并链接 `yl_slot`。独立验证时在本目录显式指定 SDK 内存组件：

```powershell
cmake -S . -B build -DYL_SLOT_CAPACITY=8192 "-DYL_MEMORY_SOURCE=$((Resolve-Path ../../../BetterM1-SDK/bsp/memory).Path)"
cmake --build build --config Release
ctest --test-dir build -C Release --output-on-failure
```

## 调用约定

单前台所有者，静态分配独占 `yl_slot_t`，无动态内存、ISR、设备访问、ELF 解析、跳转或入口指针。所有翻译单元使用相同容量（34–8192 B，默认 8192）。禁止把对象本身或指针直接反序列化。按以下顺序串行调用：

1. `yl_slot_begin(s,total)` 使用内置 34 B ASCII 样本，无 NUL。或 `yl_slot_begin_ref(s,total,local_hello,sizeof local_hello)`，其中 `local_hello` 是独立审核后在本机编译嵌入的 `static const uint8_t[]`，直至 reset 必须稳定且只读；只有 `total` 来自报文。与数据同源的参考或摘要不可信。参考大小必须与报文总长精确一致。新 begin 清除上一轮全部内容。
2. `yl_slot_put(s,offset,bytes,len)` 仅接收连续非空分片，传入实际可读字节数，来源在本次调用期间稳定。逐字节比较后复制。乱序、重复片、越界、与上下文重叠、校验失败均清空。ARM 通过 SDK 比较低/4/C 视图，宿主比较真实指针区间。重传从 begin 重新开始。
3. `yl_slot_finish(s)` 仅一次；检查两侧 32 B 守卫、完整长度及全部字节。成功仅表示 `s->data[0..s->used)` 此时匹配。守卫不是内存隔离，也不防上下文任意损坏。
4. **传输层**在拔线、复位、取消、超时、帧解析失败或消费完成时调用 `yl_slot_reset(s)`，并丢弃残留帧。组件不自行感知 USB 连接。任何失败都令当前对象失效。清空对整个对象逐字节写零；清空与最终比较为线性操作，避免在 ISR 内调用。尚未测量板上时延及功耗。

## USB 布局与执行门槛

依据并列 Labs `modules/usb_sdk/build.py` 选用的 `modules/cdc_physical/app/module.ld`（`HOSTED_ACTIVE`），P `[015e4000,015f4000)` 为托管镜像，RW 起点 `415ee000`，前 424 B 报告，`415f1fe0` 起 32 B 守卫及 8192 B 栈。RW 总额 16352 B，不是空闲量。旧 [L0](../../profiles/monitor.ld) 隔离槽 P `[015e2000,015e7000)` 与之相交，不能直接并用。

`yl_slot_layout_ok` 仅检查该版本 RW 内对象与独占 512 B DMA 槽的 32 B 起始对齐、边界、4 视图和规范区间冲突。**不自动调用，也不证明内存可用**。必须核对最终链接图、实际对象地址、其他 data/bss、DMA、栈高水位和生命周期。改布局或报告长度后重新审核。默认 ARM 对象 8272 B，大于私有栈；ARM GNU `-Os` 单独目标文件 text 815 B，不含 SDK、额外参考与链接填充，单函数最大静态栈 24 B，非调用链峰值。

任何后续执行设计须另行验证独立地址授权、完整 ELF 段/零尾及入口、W^X、CPU 模式和 ABI、独立栈与守卫、向量及 IRQ/FIQ、MMU 与 D/I 缓存同步、看门狗和异常返回。依 SDK `docs/M1_USB_DMA.md`、`docs/M1_USB_BOARD.md`、`docs/ARM926_CACHE.md`，CPU 地址归一化不授予 DMA 映射；控制器、时钟、中断和原厂任务须明确交接，未证实 DMA 停止不得回收缓冲或卸载镜像。数据校验成功不构成以上任何条件的证据。
