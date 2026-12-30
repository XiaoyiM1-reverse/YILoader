# SD Loader · 3.2-f2 / RETURNABLE

## 构建输入

GNU Arm、Ninja、CMake 3.21+、Python 3.12。以下命令在 YILoader 根目录执行。`images` 为人工审核过的三个文件所在目录，名称严格为 `HELLO.ELF`、`TIMER.ELF`、`LOGGER.ELF`。基础示例默认输出小写，复制时转换为上述大写。使用含 `startup/returnable.ld` 的 SDK 构建示例。加载器本身只需要已固定的 SDK 子集。

```powershell
cmake --preset arm-sd "-DYILOADER_TRUSTED_DIR=$((Resolve-Path images).Path)"
cmake --build --preset arm-sd
```

离线联调可加 `-DFETCHCONTENT_SOURCE_DIR_BETTERM1_SDK=<绝对路径>`。输出目录 `out/arm-sd/platform/hosted_f2`。构建时固定三个文件的 SHA-256、段描述及含补零区的内存摘要，运行时同时核对 SDK CRC。切换已有文件只替换 `TEST.ELF`；新编译的不同字节需重新审核并构建名单。不是数字签名或通用插件机制。

## 内存与时序

| 资源 | 约定（右端不含） |
|---|---|
| 宿主入口 | `0x015DA020`；PLUS 共 106528 B，含 32 B 头 |
| ELF RX | `0x015E4000..0x015EE000`，ARM 状态，入口在首字 |
| ELF RW | `0x415EE000..0x415F1FE0`，含 BSS |
| 栈 | `0x415F2000..0x415F4000`，8 KiB，8 B 对齐 |

只读 FAT32 → 验证并装载两个 PT_LOAD → 清 BSS、复核 → 关闭、卸载和解绑 → 写缓冲排空及宿主缓存维护 → RX 别名比较 → 独立栈进入 `_start` → `main(void)` → 返回值及三处 32 B 保护区检查。无 Loader 回调。宿主调试 ELF 的 `.text` 和 `.yldata` 共用 RWE 段，保留原平坦打包布局；权限标志不提供运行时隔离。详见[布局检查](../memory/p1a/README.md)。

## 试验与诊断

仅用于备份后的 3.2-f2 FAT32 测试卡。卡根目录放 `M1PLUS.BIN` 与一个改名为 `TEST.ELF` 的样本。先移走旧 `LCDFAT.BIN`。拔线、关闭无线、冷启动，取景稳定后半按松开一次。先 Hello，再 Timer，分别等待写卡结束、正常关机取报告。Timer 只验证回绕算法。Logger 使用 f2 任务及插拔协调；电脑预装 pyserial，在拔线状态运行 `python tools/yilink/logger_rx.py --execute --out run01.jsonl`，半按后约 2–3 秒接线，观察首条和千条汇总，等待约 120 秒会话结束。异常时停止重复触发。装载路径只读，但宿主会尝试写 512 B 报告。

报告小端 128 字，全字和模 2^32 为零；字 0 为 `54414644`，字 4 为 `50314101`（固定标记，不是唯一会话编号）。字 2 是加载器结果；字 3 非零会抑制保存。字 16/17 为样本 CRC/长度；字 26 为镜像诊断；字 33/35 应均为 1；字 34 按有符号解释，Hello/Timer/Logger 分别期望 42/3/0。单独核对 PC 日志，返回零不代表交付完成。

非冷启动、非独占接管。时钟或 SD 恢复失败时缺失报告不等于成功。Logger 未确认回调、撤钩或 USB 停止时可保留镜像，不保证返回；ACK 不证明原厂回调全部退出。禁在同一实机会话覆盖旧槽。模拟 30 次调用不代表相机已支持常驻切换。USB 重初始化及 SD 二次交接只在模型评估。
