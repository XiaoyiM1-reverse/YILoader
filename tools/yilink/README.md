# YILink · MON-01 PC 观察器

从 YILoader 仓库根运行。默认仅打印方案，不导入 pyserial、不枚举或打开串口、不创建日志。离线测试只用 Python 标准库和模拟时钟/串口：

```powershell
python -B tools/yilink/yilink.py
python -B -m unittest discover -s tools/yilink -v
```

## 实机观察（仅显式 `--execute`）

先断开已有的 FFFE:0CDC。准备一个尚不存在的日志路径，父目录需存在：

```powershell
python -m pip install pyserial
python tools/yilink/yilink.py --execute --wait 90 --duration 135 --timeout 3 --jsonl mon01-001.jsonl
```

1. 看到 `ready` 再让设备枚举。只接受新出现的唯一 FFFE:0CDC；启动时已存在或有多个匹配均退出。不选择任意 COM 口，不重连。
2. 打开 115200 8N1、置 DTR，从此刻开始计时。依次验证 HELLO 身份、STATUS 和随机 16 字节 PING 回显，各请求只发一次。之后只收心跳和日志。没有上传、执行模块或复位命令。
3. `--wait` 是枚举等待上限，`--duration` 是 DTR 后观察窗口（含握手），`--timeout` 分别限制每条响应和相邻心跳（首个从 DTR 算起），单位均为秒。建议超时明显大于 1 秒心跳周期。主机按单调时钟自动计时，读轮询约 50 ms，端口复查约 250 ms，实际受系统调度影响。

## 记录与判断

标准输出逐行 JSON；可选 `--jsonl` 独占新建同内容 UTF-8 文件，每行刷新。`t_ms` 自观察器开始记录起算；`connected` 含 `port`、`duration_s`。`request` 含 `command`；收发帧均记 `seq` 和 `payload_hex`。`hello`、`status`、`ping` 表示对应响应通过校验。`heartbeat` 的 `gap_ms` 是主机读到该帧与上一心跳（首帧为 DTR）间隔。`log.text` 按帧解码 UTF-8，跨帧字符可能出现替换符；原始字节以 `payload_hex` 为准。

| 末事件 | 含义 | 退出码 |
|---|---|---|
| `done` | 观察窗口结束、三次响应通过且至少收到一次心跳。`duration_ms` 是主机窗口，`heartbeats` 是接收数。 | 0 |
| `disconnected` | 观察结束前匹配端口消失。串口 I/O 报错时额外复查约 500 ms。 | 1 |
| `timeout` | 枚举、命令、心跳超时或窗口过短 | 1 |
| `error` | 端口冲突、协议错误、心跳序号不连续、其他 I/O 错误或人工中断 | 1；人工中断 130 |

提前离线不追加 `done`，即使预期固件会主动退出。离线本身不区分正常退出、复位或拔线；驻留证据请使用实际首末心跳时间和设备计数，而非 `duration_s`。主机端不对 `crc_errors` / `header_errors` 累计值作合格判定。参数错误、依赖缺失或日志打开失败可在记录开始前退出。

## 线格式

小端 `<2sBBHH>`：`YL`、版本 1、类型、序号、载荷长度（0–128）；随后是载荷和 `<I>` 的 `zlib.crc32(头+载荷)`。响应使用请求类型 OR `0x80`，序号不变。HELLO=1 空请求返回 ASCII `MON-01`，PING=2 原样回显，STATUS=3 空请求；STATUS 响应和每秒 HEARTBEAT=4 都是 `<IIII>`：`uptime_ms, valid_requests, crc_errors, header_errors`。LOG=5 为日志字节。接收器可跨读拼帧、一次处理多帧，跳过魔数前的杂字节；版本、长度或 CRC 异常则终止观察。
