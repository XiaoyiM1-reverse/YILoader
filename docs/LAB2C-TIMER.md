# Lab2-C · 计时器诊断（3.2-f2）

本包只找上轮退出码 `0x107` 对应的具体条件。**不打开自研 SD Host 窗口、不发自研 SD 命令、不改计时器，也不碰占位文件。** 原厂文件服务仍负责加载模块、保存诊断文件。

1. 用原来的专用测试卡，备份旧模块和上轮报告。只把本包的 `M1PLUS.BIN` 放到卡根目录。`LC2RSV.BIN` 保持原样。
2. 安全弹出，关机插卡；开机等取景稳定，半按松开一次，不拍照、不回放。等约 10 秒，确认写卡结束后正常关机取卡。本包没有提示音；异常或重启就停止重试，取卡保留现有文件。
3. 取回 `LC2TMR.BIN`；若没有，也请保留 `LC2TPRE.BIN` 并说明相机表现。与旧版文件名不同，不要拿旧 `LC2POST.BIN` 代替。

```powershell
$tag = (Get-Content -Raw .\MANIFEST.json | ConvertFrom-Json).tag
python .\decode_lab2c_rtos.py .\LC2TMR.BIN --kind post --tag $tag
```

`before_wait` / `after_wait` 是未持端口锁时，原厂延时调用前后的读数；`oem_tick_delta` 是同一窗口的原厂 tick 差值。`at_original_guard` 是拿到锁后、原检查点的两个原始寄存器。`control_mismatch` 和 `count_out_of_range` 分开记录；若两项都是 false，也会照样退出。这份报告只判读计时器，不算读写通过，也不直接推定计时器频率。
