from __future__ import annotations

import argparse
import asyncio
from collections.abc import Sequence
from contextlib import suppress

from pydantic import ValidationError

from hirocorebot import Adapter, HiroProtocol, setup
from hirocorebot.versions import VERSION


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hiro.onebot", description="HiroCoreBot OneBot v11 service")
    parser.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    _build_parser().parse_args(argv)
    try:
        logger, cfg = setup()
    except FileNotFoundError as exc:
        print(exc)
        return 0
    except ValidationError as exc:
        print(exc)
        return 1

    logger.info("HiroCoreBot")
    try:
        adapter = Adapter(impls=cfg.connections, access_token=cfg.access_token)
        protocol = HiroProtocol(cfg, adapter)
    except ValueError as exc:
        logger.error(f"启动失败: {exc}")
        return 1
    # protocol.run() cleans up and logs the exit; asyncio.run re-raises KeyboardInterrupt afterwards.
    with suppress(KeyboardInterrupt):
        asyncio.run(protocol.run())
    return 0
