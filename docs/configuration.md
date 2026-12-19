# 配置

首次运行会自动生成 `appconfig.json`，编辑后重启。

仓库附有 `appconfig.schema.json`（由 `BotConfig` 模型自动生成）。保留配置开头的 `$schema` 字段后，VS Code / IDEA 等编辑器即可获得自动补全与校验。模型有改动时可运行：

```shell
uv run python scripts/gen_schema.py
```

## 完整示例

示例里把四种连接类型都写了一遍，实际只保留自己要用的那条，其余删掉即可；`connections` 数组里可以同时存在多条。

```json
{
  "$schema": "./appconfig.schema.json",
  "log_level": "INFO",
  "log_nf": true,
  "access_token": "",
  "api_workers": 4,
  "event_compatibility": {
    "reaction_event_type": "reaction"
  },
  "connections": [
    {
      "type": "HTTP",
      "url": "http://127.0.0.1:3000"
    },
    {
      "type": "HTTPPost",
      "url": "http://127.0.0.1:8080/onebot",
      "timeout": 5,
      "secret": ""
    },
    {
      "type": "ForwardWebSocket",
      "url": "ws://127.0.0.1:5004"
    },
    {
      "type": "ReverseWebSocket",
      "url": "ws://127.0.0.1:8080",
      "api_url": "",
      "event_url": "",
      "use_universal_client": false,
      "reconnect_interval": 3000
    }
  ],
  "login": {
    "uin": 0,
    "password": "",
    "protocol": "linux",
    "fetch_appinfo": false,
    "signer_url": "https://sign.lagrangecore.org",
    "signer_token": "",
    "use_custom": false,
    "appinfo_path": "./appinfo.json",
    "use_custom_sign_provider": false,
    "sign_provider_path": "./sign_provider.py",
    "sign_provider_entry": "sign_provider",
    "setup_watchdog": false,
    "use_ipv6": false,
    "use_optimum": true
  },
  "heartbeat": {
    "enabled": true,
    "interval": 15000
  }
}
```

## 字段说明

| 字段 | 说明 |
|------|------|
| `$schema` | schema 文件路径，只给编辑器做补全和校验用，程序解析时会忽略 |
| `log_level` | 日志级别：`TRACE` / `DEBUG` / `INFO` / `WARNING` / `ERROR` / `CRITICAL`，**请注意 `DEBUG` 的语义差异**（见下方说明） |
| `log_nf` | 是否为日志输出启用 NerdFont |
| `access_token` | 鉴权 Token，配置后 HTTP / 正向 WebSocket / 反向 WebSocket 需携带（留空表示不鉴权） |
| `api_workers` | API 请求并发 worker 数，默认 `4`，必须大于等于 `1` |
| `event_compatibility.reaction_event_type` | reaction 事件下发类型，可选 `reaction` 或 `group_msg_emoji_like` |
| `connections` | 通信连接列表（见下方[连接类型](#连接类型)） |
| `login.uin` | QQ 账号（不要真的写0哦） |
| `login.password` | 登录密码；留空走扫码登录，`android_phone` / `android_pad` 协议必填 |
| `login.protocol` | 协议类型：`linux` / `macos` / `windows` / `android_phone` / `android_pad` |
| `login.fetch_appinfo` | 是否在启动时从签名服务器获取协议参数，默认 `false` |
| `login.signer_url` | 签名服务地址（默认模板值为 `"https://"`，见[登录与签名](login.md)） |
| `login.signer_token` | 签名服务 access token |
| `login.use_custom` | 是否加载自定义协议参数；设为 `true` 后读取 `appinfo_path` 指定的 JSON 文件 |
| `login.appinfo_path` | 自定义协议参数文件路径，默认 `./appinfo.json`，相对当前工作目录 |
| `login.use_custom_sign_provider` | 是否改用自定义 sign provider；设为 `true` 后从 `sign_provider_path` 加载 |
| `login.sign_provider_path` | 自定义 sign provider 文件路径，默认 `./sign_provider.py`，相对当前工作目录 |
| `login.sign_provider_entry` | 该文件中作为入口的方法名，默认 `sign_provider` |
| `login.setup_watchdog` | 是否启用看门狗；连续 10 分钟没有处理事件时触发重新登录 |
| `login.use_ipv6` | 是否使用 IPv6 连接 |
| `login.use_optimum` | 是否启用最优服务器选择 |
| `heartbeat.enabled` | 是否启用心跳 |
| `heartbeat.interval` | 心跳间隔（毫秒），必须大于 `0` |

`log_level` 里 **`DEBUG` 的权重高于其他级别**（`TRACE=-1`、`INFO=0`、`WARNING=1`、`ERROR=2`、`CRITICAL=3`、`DEBUG=10`），所以设为 `DEBUG` 时只会输出 `DEBUG` 日志；想看全部日志请用 `TRACE`，
~~这是作者个人习惯推出的一项刻意设计（）~~

`api_workers` 主要影响并发 API 请求，相关测试说明见 [性能基准](benchmark.md)。

## 登录

QQ 登录、协议参数、签名服务和自定义 sign provider 见 [登录与签名](login.md)。

## 事件兼容

`event_compatibility.reaction_event_type` 默认值为 `reaction`。设置为 `group_msg_emoji_like` 后，群表情回应事件的 `notice_type` 会使用该兼容名称，其余字段保持不变。

```json
{
  "event_compatibility": {
    "reaction_event_type": "group_msg_emoji_like"
  }
}
```

## 心跳

```json
{
  "heartbeat": {
    "enabled": true,
    "interval": 15000
  }
}
```

`interval` 的单位是毫秒，必须大于 `0`。

## 连接类型

| 连接类型 | `type` 值 | 说明 |
|----------|-----------|------|
| HTTP | `HTTP` | 在 `url` 指定的地址提供 HTTP API 服务（`GET` / `POST /:action`） |
| HTTP POST | `HTTPPost` | 将事件上报到 `url` 指定的 Webhook，可配置 `secret`（HMAC-SHA1 签名，留空不签名）与 `timeout`（默认 `0`，为 `0` 时不设置超时） |
| 正向 WebSocket | `ForwardWebSocket` | 在 `url` 指定的地址监听，提供 WebSocket 服务供 OneBot 客户端连接 |
| 反向 WebSocket | `ReverseWebSocket` | 主动连接 `url` 指定的服务端，可配置 `api_url`、`event_url`（留空时沿用 `url`）、`use_universal_client`、`reconnect_interval`（毫秒，默认 `3000`） |

各类连接对应的字段定义见 `src/hirocorebot/config.py` 中的 `HTTPConfig`、`HTTPPostConfig`、`ForwardWebsocketConfig`、`ReverseWebsocketConfig`。
