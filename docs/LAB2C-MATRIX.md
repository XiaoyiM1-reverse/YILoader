# Lab2-C · 已编号的 3.2-f2 验证包

按 `WINDOW → PROBE → READ` 顺序，一次只放一个包的 `M1PLUS.BIN` 到原专用测试卡根目录。照常备份旧模块和报告；保持 `LC2RSV.BIN` 原位置、内容不变。每轮安全弹出、关机插卡、拔 USB，开机等取景稳定，半按松开一次；不拍摄、不回放，等约 10 秒并确认卡写入结束后正常关机。没有提示音。

| 模式 | 检查 | 正常报告 | 仅有前置报告时 |
|---|---|---|---|
| `window` | 记录进入前、保留 IRQ 的禁止调度窗口及恢复后；不切换 SD 门控 | `LC2WIN.BIN` | `LC2WPRE.BIN` |
| `probe` | 短暂打开、读取并恢复 SYS_B 主机门控；不写 Host 寄存器、不发送 SD 命令 | `LC2HOST.BIN` | `LC2HPRE.BIN` |
| `read` | 借用原厂已初始化的 Host，PIO 读固定 LBA 1619904，与参考逐字节比对并恢复 | `LC2READ.BIN` | `LC2RPRE.BIN` |

每包独立复核时基与借用条件。READ 不发送 SD 写命令、不复位控制器、不走原厂 FAT 读取目标扇区。所有包的启动模块和报告文件仍由原厂文件服务加载、保存；不要把它理解为卡上完全没有原厂写操作。`probe` 或 `read` 若出现异常、重启或缺少结果报告，不要重试或继续下一包；若只生成前置报告，把它和实际现象一同保留。恢复后确认取景与回放正常。

```powershell
$tag = (Get-Content -Raw .\MANIFEST.json | ConvertFrom-Json).tag
python .\decode_lab2c_rtos.py .\LC2WIN.BIN --kind post --tag $tag
```

对应阶段将命令中的文件名换为表中报告名。只有 `passed: true` 且相机恢复正常，才继续下一包；各阶段模拟通过不等于实机通过。
