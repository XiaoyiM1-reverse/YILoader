# Monitor v0.1 — MON-01

## 接口与时序

`yl_telemetry` 为前台串行调用库，依赖 SDK Log，独立于 USB 寄存器。`yl_mon_init` 建立毫秒基准，`yl_mon_step` 每次最多交付一帧；调用者保留未发完的后缀。RX 可用量为 140 减去解析器保留字节。断开时传入 connected=false 丢弃残帧。无请求时仍需轮询。

| 字段 | 定义 |
|---|---|
| 帧 | YL、版本 1、类型、序号 u16、长度 u16、0–128 B 载荷、CRC32 u32；小端，CRC 覆盖头和载荷 |
| 1 / 2 / 3 | HELLO、PING、STATUS；响应置位 0x80，序号不变 |
| 4 | 心跳，连接起每 1000 ms 到期；响应优先，迟到不补发 |
| 5 | 日志；`yl_monitor_log_frame_build` 返回线上总长度，含 12 B 开销；容量不足不消费 |
| 状态载荷 | 4 个 u32：运行毫秒、有效请求、CRC 错误、帧头错误 |

CRC 仅检测传输差错。当前值守服务不接收程序，不提供运行指令。[数据槽](memory/README.md)只在离线测试使用。主机与计时见 [YILink](../tools/yilink/README.md)。
