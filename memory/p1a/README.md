# P1-A · MON-01 离线配对检查

在 YILoader 根目录运行（Python 3.8+，标准库）。参数均可选，`--trace` 要求同时指定 `--module`。无参数仅输出预测；退出 0 表示所给输入符合选定模型，2 为检查失败。输出 JSON，数值十进制。本程序不写设备、不执行 ELF、不生成包，也不改变旧 L0 策略。

```powershell
python -B memory/p1a/test_p1a.py -v
python -B memory/p1a/check_p1a.py
$d='../BetterM1-Labs/out/monitor/c58676e4'
python -B memory/p1a/check_p1a.py --loader "$d/loader.elf" --module "$d/TEST.ELF"
```

## 固定 P 布局（十六进制，右端排他）

依据 Labs `modules/cdc_physical/{loader.ld,loader.c,app/module.ld}` 的 HOSTED_ACTIVE、当前 `platform/hosted_f2/lab2d_storage.c` 和 `loader/gen_trusted.py`。SDK 低/4/C 三个完整 VA 窗口分别减 0、40000000、C0000000 得规范偏移 P；先拒绝跨窗、回绕和空段，再比较 P。P 用于别名冲突检查，不等同已确认的总线地址。不同所有者的边界均为 32 B 行。旧 L0 槽 `015e2000..015e7000` 与该布局相交，勿叠加。

| P | 用途 |
|---|---|
|015da000..015da020|外部头，计一次|
|015da020..015e3fe0|宿主低视图正文及 state、4 视图 RW、链接空隙；`host_free` 是末段到守卫的间隔|
|015e3fe0..015e4000|外下守卫|
|015e4000..015ee000|模块低视图 RX，最多 40960 B，首条 ARM 指令文件支持|
|015ee000..015f1fe0|模块 4 视图 RW，最多 16352 B，含 BSS；若有 424 B 报告也在此内|
|015f1fe0..015f2000|栈下守卫|
|015f2000..015f4000|向下增长 8192 B，初始 SP=415f4000|
|015f4000..015f4020|外上守卫|

loader 要求未剥离的 ARM ELF32：三段低 LMA、全部有文件支持，最后一段是零填充的 65600 B 预留。宿主第一段因合入 `.yldata` 可为 RWX，明确输出 `host_rwx`；这不是模块的权限规则。`state` 对象须 32 对齐、8708 B，按源结构前 8192 B 为 4 视图任务栈，不再加算；无独立宿主栈哨兵或高水位证明。客体 ELF 恰好 RX、RW 两段，VA=LMA，RX 无零尾；按文件区间复制，RW 补零，再检查三处 32 B `A6`。`check_guards` 也可用于返回阶段的模拟内存快照和期望栈顶。符号、程序头检查不替代可信摘要、报告内容或运行时栈测量。

FAT 流式读取，不在装载区重复计整文件。模块文件上限沿用当前生成器 32 MiB；`fits_old_file_cap` 仅比较历史 64 KiB 门，实际还受扇区读取次数等限制。C58676E4 参考：包 106528 B；宿主末端间隔 15040 B；模块文件 37640 B，RX 30364 B，RW 445+7171 B，分区余量 10596/8736 B，不能合并使用。

## 缓存顺序与证据

`expected_trace` 给出 Labs `enter` 路径的成功事件数组。`--trace` 输入同格式 JSON 数组（≤4096 B），严格比较事件、地址、长度与顺序。4 别名写入/清零 → 守卫和 I/O 检查 → drain → drop C → drop 低 → flush I → 低/4 比较完整 RX → 入口及独立 SP → 返回查守卫。两个 `drop` 的**末地址包含在内**，覆盖整个 64 KiB 槽。没有输入实测轨迹时只输出期望值。

这只复核调用序列，不证明 ROM 函数语义、缓存一致或 MMU 权限。依据 SDK `docs/ARM926_CACHE.md` E0–E7，仍需事先排除旧脏别名或写前 clean+invalidate 并 drain、确认 MVA/FCSE、独占访问与 DMA 静默、外部同步和预取同步；不得在非缓存写后把旧脏副本写回。模型不测功耗、时序及宿主调度。

## 三项独立预测

* L1R：64 KiB 数据专用试验，与客体不并存。`residency([(0,65535),(60,65535)])` 检查 0 起始、整秒严格递增、60–300 秒终点及每个采样点 16 个 4 KiB 页的全通过位图。采样间连续所有权未证。
* L1X：`extended_fetch(0x015edffc,4)` 验证假设的扩展 ARM 取指区间位于旧 77488 B 包线之后、固定 RX 上界之前，返回覆盖的完整行。旧线只是对比基准；真实 ELF 入口仍固定，不把地址落点视为执行证据。
* L2：只将槽加到 256 KiB，保留外守卫和栈，预测包 303136 B，比当前 loader 链接断言 `015ff000` 超 151584 B。负余量不改变 CLI 退出码；实际 ELF 检查始终限定 MON-01，不启用扩容。
