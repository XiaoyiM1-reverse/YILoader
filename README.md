# YILoader

小蚁 M1 的开发期加载器及实验验证工程，面向 [XiaoyiM1-reverse](https://github.com/XiaoyiM1-reverse) 社区协作。[BetterM1-SDK](https://github.com/XiaoyiM1-reverse/BetterM1-SDK) 独立维护，YILoader 通过 Git 子模块锁定经过验证的版本。

2026-12-29：Lab2-C RW5 在原厂已初始化的卡上完成单扇区 PIO 读取、预留区写入、读回和恢复。下一步是通用块设备；独立冷启动尚待验证。见 [MAIN.ELF 双路径部署与启动契约](docs/MAIN-ELF.md)。

```sh
git clone --recurse-submodules https://github.com/XiaoyiM1-reverse/YILoader.git
cd YILoader
```

已有普通克隆时，执行 `git submodule update --init --recursive`。GitHub 的 Download ZIP 不包含 SDK 子模块内容；完整构建请使用 Git 克隆。无需原厂镜像或私人模拟环境。

| 目录 | 负责什么 |
| --- | --- |
| [`BetterM1-SDK/`](BetterM1-SDK/README.md) | 公共 CPU/MMIO、板级接口、SD 驱动和原生测试 |
| `src/`、`include/`、`linker/` | YILoader 入口、宿主适配、实验代码及链接布局 |
| `tools/` | 报告解析、合成测试和 Lab2-C ARM 寄存器模型 |

## 先跑电脑端测试

在仓库根目录，用 Python 3.10+ 运行：

```sh
python -B tools/test_host.py
```

无需相机、SDK、原厂镜像或第三方 Python 包。测试使用合成输入，覆盖报告解码、参考扇区处理和卡布局校验，不访问物理卡。

## 可选：SDK 原生测试

需要 CMake 3.21+ 和原生 C11 工具链：

```sh
cmake -S BetterM1-SDK -B out/sdk-host -DCMAKE_BUILD_TYPE=Debug
cmake --build out/sdk-host --config Debug
ctest --test-dir out/sdk-host -C Debug --output-on-failure
```

## 可选：ARM 交叉构建和模拟

安装 Arm GNU Toolchain、CMake 3.21+ 和 Ninja，确保工具链在 PATH。工作目录为本仓库根目录。显式选择一个实验；Lab1 和 B619 建议用不同的构建目录。

```sh
cmake -S . -B out/arm-lab1 -G Ninja "-DCMAKE_TOOLCHAIN_FILE=cmake/arm-none-eabi.cmake" "-DYILOADER_EXPERIMENT=lab1"
cmake --build out/arm-lab1
cmake -S . -B out/arm-b619 -G Ninja "-DCMAKE_TOOLCHAIN_FILE=cmake/arm-none-eabi.cmake" "-DYILOADER_EXPERIMENT=b619"
cmake --build out/arm-b619
```

构建使用锁定的 SDK。CMake 产出 ELF 和裸负载并校验布局，不生成实机部署包。原 Python 构建器保留用于产物对照，历史实验入口见[实验索引](docs/EXPERIMENTS.md)。

Lab2-C 使用公开的 Unicorn 依赖运行仓内的合成寄存器模型。推荐在 Python 虚拟环境中执行：

```sh
python -m pip install -r requirements-model.txt
python -B tools/check_lab2c_flow.py
```

这个模型覆盖读写、错误注入及报告核验，不模拟整台相机，也不验证真机交接或复位。仓库不附原厂固件、实机报告或卡包。

## 给测试者的边界

- **默认只测电脑端。** 早期 Lab2-C 读写版曾黑屏重启；RW5 的单次共存成功不代表其他卡或版本已验证。历史部署步骤不作为其他测试者的上机入口。请勿把模拟或交叉构建产物装进相机。
- 报告结果时附仓库提交号、工具链版本、命令及完整错误信息；说明是主机、ARM 模型还是实机结果。用合成样本复现，勿附整卡镜像或校准信息。

[贡献指南](CONTRIBUTING.md) · [实验索引](docs/EXPERIMENTS.md) · [BetterM1-SDK 路线图](https://github.com/XiaoyiM1-reverse/BetterM1-SDK/blob/main/docs/SDK_ROADMAP.md)
