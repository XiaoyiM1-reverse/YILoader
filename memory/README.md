# PLUS 离线布局检查

在 YILoader 根目录运行，Python 3.8+，仅标准库：

```powershell
python -B memory/check_layout.py
python -B memory/check_layout.py --main ../BetterM1-Firmware/build/arm-local/MAIN.ELF
python -B memory/check_layout.py --monitor out/monitor.elf --extra 32
python -B memory/check_layout.py --module out/TEST.elf
python -B memory/check_layout.py --level L1   # 预测可读，退出 1
python -B memory/test_layout.py -v
```

JSON 中的字节数与地址均为十进制，区间右端排他。退出 0 仅表示所选预算符合 L0；1 表示预测超预算或档位高于 L0；2 表示参数或 ELF 检查失败。未给 ELF 时只做预算，实际检查的文件类型才会有 `monitor`、`main` 或 `module` 字段。`--extra` 只增加预测开销，必须含对齐填充且为 4 的非负倍数，不移动已链接段。主机 CTest 项为 `offline_layout`；缺 GNU Arm GCC 时跳过实际链接测试，有 objcopy 时另对比二进制正文。

## 两种预算来源

默认采用工作区参考资料 `workbench/docs/boot02/plus_capacity.md` 中 D2 eaeacd96 快照（构建不依赖该资料）。`46208 - 20480 = 25728 B` 已含 32 B 头、栈和对齐。L0 至 L4 分别将单一隔离槽替换为 20、64、256、512、768 KiB；整包预测为 46208、91264、287872、550016、812160 B。`package_free` 对应软件门 77488 B，`old_body_free` 对应历史 148 KiB 线，`plus_free` 对应 f2 文件上限 0xFD000。三者非可用堆。L1 已超软件门 13776 B，升档不改变 [运行时策略](../include/yl_capacity.h)。

`--monitor` 改用[独立 L0 链接布局](../profiles/monitor.ld)的实际 PT_LOAD，不接受旧 D2 或 Labs 自有布局。定义 `_start` 于 `.monitor.entry`，使用 `arm-none-eabi-gcc -mcpu=arm926ej-s -marm -mfloat-abi=soft -ffreestanding -nostdlib -T profiles/monitor.ld ...`。这是链接契约，不是启动代码或成品镜像。外部头未由链接器发出，计算总长时加一次。布局如下：

|范围（P）|用途|
|---|---|
|`015DA000..015DA020`|外部头|
|`015DA020..015DFFA0`|低地址 RX，随后 4 别名 RW，含 BSS 与固定填充|
|`015DFFA0..015DFFC0`|栈下守卫|
|`015DFFC0..015E1FC0`|8192 B Monitor 私有栈，向下增长，初始 SP 取 `__stack_end`|
|`015E1FC0..015E2000`|栈上守卫及槽下守卫，各 32 B|
|`015E2000..015E7000`|20480 B 隔离槽，写别名 `415E2000`|
|`015E7000..015E7020`|槽上守卫|

每段单独文件支持，所有 LMA 为低地址；整包 53280 B，其中驻留 32800 B。固定槽前的空隙已计费，状态过大即链接失败；整包余量不等于可扩展的状态空间。检查器对低、4、C 三视图先校验整段地址窗口，再归一化 VMA/LMA 并检查物理重叠；最后强制布局指定的别名、顺序、权限、对齐、栈/槽初始全零和四条 `0xA5` 守卫。槽外守卫不取代调用 ABI 自身保留字。

`--module` 和 `--main` 互斥。前者检查固定地址模块：文件最多 65536 B，全部装载段须为低地址身份映射（VMA = LMA = P），段及零尾必须落在 P `015E2000..015E6000`。任何段均不得同时可写和可执行；入口限 ARM 状态，4 字节对齐且完整首条指令在文件支持的可执行段内。余下 4096 B 含两条 32 B 守卫，模块私有栈 P `015E6020..015E6FE0` 可用 4032 B。运行时填充和复查由调用方负责；这里只检查预留空间。未传 `--monitor` 时按新布局预测包长，不声称核验了 Monitor 实物。

`--main` 独立检查 [MAIN 契约](../docs/MAIN-ELF.md)的静态 ELF32 头与程序段。逻辑 0 是槽内偏移，不映射物理向量表；不接受地址别名。输入文件含调试节最多 65536 B，按 `max(p_vaddr + p_memsz)` 计槽内跨度，含空洞与零尾，不重复收取 MAIN 内部栈。D2 参考文件 17848 B、跨度 16416 B、槽余 4064 B。此工具不读取设备、不核对运行时 CRC、不证明运行时守卫/栈高水位、缓存一致性或取指权限。
