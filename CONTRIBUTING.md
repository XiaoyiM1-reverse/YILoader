# 参与 YILoader 开发

1. 从 [README](README.md) 跑通纯 Python 测试。第一项任务可以补截断报告、校验失败或布局边界的合成用例。
2. 加载入口、实验打包、报告格式和宿主适配在 YILoader 修改；公共 SD 驱动和板级接口提交到 [BetterM1-SDK](https://github.com/XiaoyiM1-reverse/BetterM1-SDK)。先用 arm-local 联调，再发布 SDK 提交并在 YILoader PR 更新 FetchContent 完整 SHA 与调用方，附两侧测试结果。
3. 提交说明列出改动目的、执行的测试及跳过项。报告格式变更同时更新 C 端、解码端和合成测试。涉及实机的方案另行评审，写明固件版本、退出和恢复路径。
4. 不提交构建输出、原厂镜像、实机转储或校准数据。涉及外部代码和样本时，先记录来源与许可。
