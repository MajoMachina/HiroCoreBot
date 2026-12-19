# 性能基准

> [!NOTE]
> 基准测试方法和报告系 AIGC，作者不保证其准确性，数据仅供参考

基准脚本位于 [`scripts/benchmark.py`](../scripts/benchmark.py)。下面的结果测于 i5-1135G7 / 16GB / Linux，Python 3.11.11，默认 4 个 API worker：

```shell
uv run python scripts/benchmark.py --rtt-ms 20
```

`--rtt-ms 20` 会为每次模拟 QQ 协议交互增加 20 ms RTT；HTTP/WS 走本机回环，QQ 登录和服务器响应由 Stub 替代。

## 协议与端到端

| 场景 | 吞吐 | 延迟 |
|------|------|------|
| 队列分发 `send_group_msg`，8 个在途请求 | ~183 req/s | p50 43.7 ms |
| HTTP 串行 `send_group_msg` | ~37 req/s | p50 26.9 ms |
| HTTP `send_group_msg`，8 连接并发 | ~186 req/s | p50 42.3 ms |
| 正向 WebSocket `send_group_msg`，500 请求流水线 | ~174 req/s | p50 1.46 s |
| WebSocket 事件推送 | ~8,150 条/s | 500 条约 61.3 ms |

WebSocket 流水线的 p50 包含 500 个已排队请求的等待时间，不是单次请求的网络 RTT。

## API Worker 扩展性

固定 32 个在途请求，每次 QQ 交互模拟 20 ms RTT：

| `api_workers` | 群消息 | 私聊消息 |
|---------------|--------|----------|
| 1 | ~47 req/s | ~47 req/s |
| 2 | ~96 req/s | ~92 req/s |
| 4 | ~185 req/s | ~176 req/s |
| 8 | ~360 req/s | ~339 req/s |
| 16 | ~656 req/s | ~677 req/s |

默认值 `4` 是保守配置；调高 worker 数可以提升吞吐，但也请注意 QQ 服务端限流、数据库压力和实际并发量。

## CPU 与存储

| 场景 | 吞吐 | p50 |
|------|------|-----|
| API 请求 JSON 校验 | ~21,200 req/s | 44.6 µs |
| 事件序列化 | ~278,800 req/s | 3.4 µs |
| 消息段列表校验 | ~161,300 req/s | 5.8 µs |
| `to_onebot_msg` 纯文本链 | ~243,700 req/s | 3.8 µs |
| `to_onebot_msg` 混合链 | ~13,900 req/s | 68.3 µs |
| SQLite 消息写入 | ~12,800 req/s | 70.4 µs |
| SQLite 消息主键读取 | ~12,900 req/s | 71.9 µs |
| UID→UIN SQLite 查询 | ~20,700 req/s | 43.3 µs |

完整基准平均 RSS 约 95.8 MB，峰值约 102.3 MB，数据库约 1.3 MB。

真实 QQ 网络、协议服务器限流和账号所在地区都会明显影响端到端结果。
