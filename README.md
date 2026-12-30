# YILoader · 开发期加载器

YILoader 为小蚁 M1 提供目标内存容量检查与 ELF32 隔离装载策略。通用解析器和日志服务来自 [BetterM1-SDK](https://github.com/XiaoyiM1-reverse/BetterM1-SDK)，固件由 [BetterM1-Firmware](https://github.com/XiaoyiM1-reverse/BetterM1-Firmware) 独立链接。宿主工具与模型见 [BetterM1-Labs](https://github.com/XiaoyiM1-reverse/BetterM1-Labs)。

## 本地验证

[SD 独立加载器](docs/SD_LOADER.md)使用 `arm-sd`，与下述容量核心、Monitor 和历史模型分开构建。应用自行链接 SDK，不要求运行时服务表或定期让出给加载器。

[Monitor 遥测接口](monitor/README.md)与 [YILink 主机工具](tools/yilink/README.md)用于托管 CDC 值守。固定 ELF 的暂存与调用仍分别在离线环境验证。实机操作及结果见 [Labs](https://github.com/XiaoyiM1-reverse/BetterM1-Labs/tree/main/modules/monitor)。

从本仓根目录运行；先在并列 Firmware 运行 `cmake --preset arm-local` 和 `cmake --build --preset arm-local`。下列为 PowerShell：

```powershell
cmake --preset arm-local
cmake --build --preset arm-local
cmake -S . -B out/host -DYILOADER_MONITOR=ON "-DFETCHCONTENT_SOURCE_DIR_BETTERM1_SDK=$((Resolve-Path ../BetterM1-SDK).Path)" "-DYI_ELF_TEST_MAIN=$((Resolve-Path ../BetterM1-Firmware/build/arm-local/MAIN.ELF).Path)"
cmake --build out/host --config Debug
ctest --test-dir out/host -C Debug --output-on-failure
```

`arm-release` 仅构建容量核心，无网络依赖。`arm-local` 额外构建 `yl_monitor` 静态库，要求同级 SDK 导出 `BetterM1::ELF` 与 `BetterM1::Log`。`YI_ELF_TEST_MAIN` 仅用于匹配固定校验基准的固件。普通测试可省略该参数；更新固件时应独立审核校验基准。

## 旧版 Monitor 暂存限制（不适用于 arm-sd）

| 参数 | 允许范围 | 说明 |
|---|---|---|
| 输入文件 | 1 B 至 64 KiB | 文件总长度，含非装载节 |
| 隔离槽 | 4 B 至 20 KiB | 4 字节对齐，须容纳所有段及地址间隙 |
| 驻留空间 | 至少 32 B | 4 字节对齐，含头、栈、填充和保护区 |
| 驻留空间与隔离槽总和 | ≤ 77,488 B | 软件策略上限，不代表硬件可用容量 |

`yl_fits` 只检查容量。`yl_stage` 将已校验的段复制到独立缓冲区，入口为逻辑地址，不执行跳转。调用方负责缓冲区生命周期、日志初始化与串行排出。装载失败时丢弃整个槽。详见[装载与启动契约](docs/MAIN-ELF.md)。
