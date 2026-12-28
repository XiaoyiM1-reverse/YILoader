# RW4 · 仅 3.2-f2 和原专用 FAT32 测试卡

这是实际写卡实验。先备份整卡。只用原来那张 15,278,080 扇区测试卡，LC2RSV.BIN 必须仍在原位置（LBA 1619904–1619905），未移动、重建、整理碎片或重新格式化。若布局有疑问，先重新核验，不运行。核对原文件 1024 字节 SHA256 `b8b4ce98dee69574773d020953e1f12d8f6318487d08b98533471cf1bafa43db`，内容哈希不能证明物理位置。

备份原模块和旧报告，仅替换根目录 M1PLUS.BIN。安全弹出、关机插卡，电量充足，拔 USB、关闭无线。取景稳定后半按松开一次，静置至少 15 秒，不拍照、不回放，无提示音。写卡结束后正常关机。取回 LC2RW4.BIN 及完整的 LC2RSV.BIN，反馈相机表现。缺报告、异常或重启都不要重试，不要清空占位文件。

自研路径借用已初始化的控制器，临时开 SD 时钟，参考一致且第二扇区全零才尝试一次 CMD24 写第二扇区。原厂另存结果。若恢复未证则不提交结果。占位文件中的记录是写入前快照，不代表后续恢复成功。只有结果、卡上记录及实际恢复均正常才验收。

```powershell
$tag = (Get-Content -Raw .\MANIFEST.json | ConvertFrom-Json).tag
python .\decode_lab2c_rtos.py .\LC2RW4.BIN --kind post --tag $tag
python .\decode_lab2c_rtos.py .\LC2RSV.BIN --tag $tag
```
第二条命令单独显示 raw_write_evidence，退出码 1 表示不是最终报告。
