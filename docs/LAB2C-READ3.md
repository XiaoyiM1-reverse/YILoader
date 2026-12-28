# READ3 · 3.2-f2 单扇区测试

沿用备份好的专用测试卡，不移动或重建 LC2RSV.BIN。备份旧模块和同名报告，只替换卡根目录的 M1PLUS.BIN。安全弹出、关机插卡，拔 USB，关闭无线。取景稳定后半按松开一次，等至少 10 秒，不拍摄或回放。写卡结束后正常关机，取回 LC2RD3.BIN 并记录取景是否正常。无提示音，无前置报告。异常或无报告时不要重复触发；单凭缺报告无法定位执行阶段。

不提交前置文件任务。端口锁、DMA、硬件计时和门控检查通过后借用已初始化的 Host，自研 PIO 读取 LBA 1619904 并核对 512 字节。自研路径无写卡命令；退出检查允许时才投递原厂文件任务保存结果。前置条件未满足也可能生成失败报告。恢复未证时不投递。

```powershell
$tag = (Get-Content -Raw .\MANIFEST.json | ConvertFrom-Json).tag
python .\decode_lab2c_rtos.py .\LC2RD3.BIN --kind post --tag $tag
```
