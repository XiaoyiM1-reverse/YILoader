# 03 READ2 · 3.2-f2 单包实机测试

跳过旧 01/02。用同一张已备份的测试卡，保持 LC2RSV.BIN 原位置、内容不变。备份旧模块和同名报告，只替换卡根目录的 M1PLUS.BIN。安全弹出、关机插卡，拔 USB，关闭无线。开机等取景稳定，半按松开一次，不拍照、不回放。无提示音。等至少 10 秒，确认写卡结束后正常关机。返回 LC2R2PRE.BIN 和 LC2RD2.BIN，说明取景是否正常。异常、重启或缺报告时保留现场，不反复触发。

硬件计数检查 1200 至不足 48000 计数、最多 20000 轮；原厂 tick 仅记录。门控、卡状态符合条件才读 LBA 1619904 一次，512 字节逐字节核对并复核恢复。自研路径不发写命令，原厂文件服务仍写报告。恢复未证时可能只有前置报告。模型不能证明实机独占或错误恢复。

```powershell
$tag = (Get-Content -Raw .\MANIFEST.json | ConvertFrom-Json).tag
python .\decode_lab2c_rtos.py .\LC2RD2.BIN --kind post --tag $tag
```
