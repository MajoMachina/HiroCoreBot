# HiroCoreBot

纯粹 Python 的 OneBot 11 协议实现，使用 [Hiro QQ](https://github.com/MajoMachina/hiro-qq)。

*🖋この世界を正すことができるのは、私だけだ！*

![GPL-3.0](https://img.shields.io/static/v1?label=LICENSE&message=GPL-3.0&style=flat-square)
![OneBot V11](https://img.shields.io/badge/OneBot-11-black?style=flat-square)

## Why HiroCoreBot?

1. 超过90%代码系古法手搓；
2. 我敢让他每天都在我自己的账户上运行；
3. Hook方案所没有的性能：本项目直接使用协议库。

## 项目特点

本项目基本目的在于为曾经使用 Lagrange.OneBot、在 Lagrange.OneBot 停止维护后暂时不愿迁移到 milky，或期望使用基于协议库而非 hook 方案的 OneBot 实现的用户。

API、事件、消息段和通信方式的支持情况见 [OneBot 兼容范围](docs/compatibility.md)。

## 环境要求

若您使用：

- Apple M 系列或 A 系列芯片的 macOS 设备
- 几乎任何 Windows x64/arm64 设备
- 几乎任何非 musl 的 x64/arm64 Linux 发行版

则您可以跳过环境配置，前往 [Actions](https://github.com/MajoMachina/HiroCoreBot/actions/workflows/build_release.yaml) 下载打包好的可执行文件。

如果从源码运行，需要：

- Python >= 3.11
- 与所选登录协议匹配的签名服务（PC 和安卓的接口不一样，见 [登录与签名](docs/login.md)）

## 快速开始

### 方式一：使用预编译可执行文件

前往 [Releases](https://github.com/MajoMachina/HiroCoreBot/releases) 或 
[Actions](https://github.com/MajoMachina/HiroCoreBot/actions/workflows/build_release.yaml) 下载与您设备架构对应的产物（`-linux-x64` / `-linux-arm64` / `-macos-arm64` / `-windows-x64` / `-windows-arm64`）并解压，随后运行：

```shell
./hirocorebot-v<版本号>-<平台>-<架构>       # Linux / macOS
hirocorebot-v<版本号>-<平台>-<架构>.exe     # Windows
```

首次启动会在可执行文件旁自动生成 `appconfig.json` 配置模板并显示提示，填写后重启即可。源码运行时配置仍在当前目录生成。

### 方式二：从源码运行

```shell
git clone https://github.com/MajoMachina/HiroCoreBot.git
cd HiroCoreBot
uv sync
uv run hiro.onebot
```

什么你不喜欢uv？

```shell
pip install .
hiro.onebot
# 或
python -m hirocorebot
```

## 最小配置

首次启动会生成 `appconfig.json` 模板，编辑后重启。一个只启用正向 WebSocket 的最小示例如下：

```json
{
  "$schema": "./appconfig.schema.json",
  "log_level": "INFO",
  "access_token": "",
  "api_workers": 4,
  "connections": [
    {
      "type": "ForwardWebSocket",
      "url": "ws://127.0.0.1:5004"
    }
  ],
  "login": {
    "uin": 1234567890,
    "protocol": "linux",
    "signer_url": "https://sign.lagrangecore.org",
    "signer_token": "YOUR_SIGNER_TOKEN"
  }
}
```

完整字段说明、连接类型和事件兼容选项见 [配置](docs/configuration.md)。

## 文档

- [配置](docs/configuration.md)：完整配置示例、字段说明、连接类型、心跳与事件兼容
- [登录与签名](docs/login.md)：协议类型、签名服务、appinfo 与自定义 sign provider
- [OneBot 兼容范围](docs/compatibility.md)：API、事件、消息段与通信方式
- [性能基准](docs/benchmark.md)：基准脚本与参考数据（AIGC，仅供参考）
- [开发](docs/development.md)：依赖、检查命令、原生依赖说明与 schema 生成

## 性能

基准脚本和历史测试数据见 [性能基准](docs/benchmark.md)。需要注意的是，**现有测试方法和报告系 AIGC、仅供参考**。

## 开发

```shell
uv sync
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv run pyrefly check
```

更多说明见 [开发](docs/development.md)。

## 许可

GPL-3.0-or-later

## 友情链接

- [Lagrange.Milky fork](https://github.com/gotohitori0221/Lagrange.Core)
