# 开发

HiroCoreBot 使用 [uv](https://docs.astral.sh/uv/) 管理依赖与项目：

```shell
uv sync
```

## 常用命令

```shell
uv run pytest -q
uv run ruff check .
uv run ruff format --check .
uv run pyrefly check
uv run python scripts/gen_schema.py      # 根据配置模型重新生成 appconfig.schema.json
uv run python scripts/benchmark.py --rtt-ms 20
```

基准说明和历史数据见 [性能基准](benchmark.md)。

修改配置模型（`BotConfig`）后，记得重新生成并提交 `appconfig.schema.json`。

部分环境下，安装有关依赖库可能需要额外配置 OpenSSL 和 Rust 开发环境。
