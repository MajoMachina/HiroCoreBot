import asyncio
from contextlib import suppress
from typing import Any, cast

import pytest

from hirocorebot.config import BotConfig, ForwardWebsocketConfig
from hirocorebot.onebot import Adapter
from hirocorebot.protocol import HiroProtocol
from hirocorebot.utils import infomgr as im

PROVIDER_SOURCE = "\n".join(
    [
        "def make_sign_provider(sign_url, uin, guid, qua):",
        "    async def get_sign(cmd, seq, buf):",
        '        return {"sign": "ab" * 32, "token": "", "extra": "cd" * 8}',
        "",
        "    return get_sign",
    ]
)


def run(coro):
    return asyncio.run(coro)


class FakeClient:
    def __init__(self):
        self.cleared = False

    def _task_clear(self):
        self.cleared = True


class FakeHiro:
    def __init__(self, exc: BaseException | None = None):
        self.client = FakeClient()
        self._exc = exc

    async def run(self):
        if self._exc is not None:
            raise self._exc


async def make_protocol(tmp_path, hiro_exc: BaseException | None = None) -> HiroProtocol:
    protocol = HiroProtocol(BotConfig(login={"uin": 1}), Adapter(impls=[]))
    protocol.hiro = cast(Any, FakeHiro(hiro_exc))
    await im.info_mgr.init(path=str(tmp_path / "test.db"), migrate_from=str(tmp_path / "cache.json"))
    return protocol


@pytest.mark.parametrize("hiro_exc", [None, KeyboardInterrupt])
def test_protocol_run_cleans_tasks_database_and_client_on_exit(tmp_path, hiro_exc):
    async def main():
        exc = None if hiro_exc is None else hiro_exc()
        protocol = await make_protocol(tmp_path, hiro_exc=exc)
        await protocol.run()

        assert all(task.done() for task in protocol._tasks)
        assert im.info_mgr.db is None
        if hiro_exc is not None:
            assert cast(Any, protocol.hiro.client).cleared is True

    run(main())


def test_protocol_relog_keeps_background_tasks_alive(tmp_path):
    class FakeLog:
        def set_level(self, _level: str) -> None:
            return None

    class BlockingHiro:
        def __init__(self, on_start):
            self.client = FakeClient()
            self.log = FakeLog()
            self._on_start = on_start

        def subscribe(self, _ev, _fn):
            return None

        async def run(self):
            self._on_start()
            await asyncio.Event().wait()

    class SecondHiro:
        def __init__(self, on_run):
            self.client = FakeClient()
            self.log = FakeLog()
            self._on_run = on_run

        def subscribe(self, _ev, _fn):
            return None

        async def run(self):
            self._on_run()

    async def main():
        protocol = HiroProtocol(BotConfig(login={"uin": 1}), Adapter(impls=[]))
        await im.info_mgr.init(path=str(tmp_path / "test.db"), migrate_from=str(tmp_path / "cache.json"))

        observed: dict[str, Any] = {}
        first = BlockingHiro(protocol.relog)
        second = SecondHiro(
            lambda: observed.update(
                tasks_alive=[not task.done() for task in protocol._tasks],
                online=protocol.status.online,
                impl_rebound=protocol.impl.hiro is second,
                handler_rebound=protocol.handler.hiro is second,
            )
        )
        protocol.hiro = cast(Any, first)
        protocol.impl.hiro = cast(Any, first)
        protocol.handler.hiro = cast(Any, first)
        protocol._build_hiro = cast(Any, lambda: second)

        await protocol.run(relog_delay=0)

        assert first.client.cleared is True
        assert observed["tasks_alive"] and all(observed["tasks_alive"])
        assert observed["online"] is False
        assert observed["impl_rebound"] is True
        assert observed["handler_rebound"] is True
        assert all(task.done() for task in protocol._tasks)

    run(main())


def test_connector_close_stops_uvicorn_server():
    async def main():
        adapter = Adapter(impls=[ForwardWebsocketConfig(url="ws://127.0.0.1:0")])
        await adapter.setup()
        task = asyncio.create_task(adapter.connector.run())
        for _ in range(200):
            if adapter.connector._servers and adapter.connector._servers[0].started:
                break
            await asyncio.sleep(0.01)
        assert adapter.connector._servers and adapter.connector._servers[0].started

        await adapter.close()
        for _ in range(200):
            if task.done():
                break
            await asyncio.sleep(0.01)
        assert task.done()

    run(main())


def test_adapter_cycle_survives_connector_crash(monkeypatch):
    async def main():
        adapter = Adapter(impls=[ForwardWebsocketConfig(url="ws://127.0.0.1:0")])
        await adapter.setup()

        async def crash() -> None:
            raise RuntimeError("connector crashed")

        monkeypatch.setattr(adapter.connector, "run", crash)
        task = asyncio.create_task(adapter.cycle())
        for _ in range(300):
            if adapter._connector_task is not None and adapter._connector_task.done():
                break
            await asyncio.sleep(0.01)

        assert not task.done()
        assert adapter._connector_task is not None and adapter._connector_task.done()
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task

    run(main())


def test_invalid_listen_url_is_rejected():
    with pytest.raises(ValueError, match="连接地址无效"):
        Adapter(impls=[ForwardWebsocketConfig(url="")])


def test_lifecycle_events_disable_once_and_mark_connections_online():
    class RecordingAdapter:
        def __init__(self):
            self.calls = []

        async def trigger(self, event):
            self.calls.append((event.meta_event_type, event.sub_type, event.self_id))

    async def main():
        adapter = RecordingAdapter()
        protocol = HiroProtocol(BotConfig(login={"uin": 123}), cast(Any, adapter))
        assert protocol.status.online is False

        await protocol.emit_lifecycle("disable")
        await protocol.emit_lifecycle("disable")
        await protocol.emit_lifecycle("connect")

        assert adapter.calls == [("lifecycle", "disable", 123), ("lifecycle", "connect", 123)]
        assert protocol.status.online

    run(main())


def test_default_signer_url_embeds_token_and_uses_hiro_signer():
    cfg = BotConfig(login={"uin": 123, "signer_url": "https://sign.example.com", "signer_token": "tok"})
    protocol = HiroProtocol(cfg, Adapter(impls=[]))

    assert protocol.adapter.connector.self_id == 123
    assert protocol.hiro._custom_sign_provider is None
    assert protocol.hiro._sign_url == "https://tok@sign.example.com/api/sign/sec-sign"


def test_custom_sign_provider_is_loaded_and_reused_when_hiro_is_rebuilt(tmp_path):
    path = tmp_path / "provider.py"
    path.write_text(PROVIDER_SOURCE, encoding="utf-8")
    cfg = BotConfig(
        login={
            "uin": 123,
            "use_custom_sign_provider": True,
            "sign_provider_path": str(path),
            "sign_provider_entry": "make_sign_provider",
        }
    )
    protocol = HiroProtocol(cfg, Adapter(impls=[]))
    factory = cast(Any, protocol.hiro._custom_sign_provider)
    assert callable(factory)

    get_sign = factory(protocol.hiro._sign_url, 123, "00" * 16, "V1_LNX_NQ_3.2.26_46494_GW_B")
    assert asyncio.run(get_sign("MessageSvc.PbSendMsg", 1, b"\x00")) == {
        "sign": "ab" * 32,
        "token": "",
        "extra": "cd" * 8,
    }

    rebuilt = protocol._build_hiro()
    assert rebuilt._custom_sign_provider is factory
    assert rebuilt.use_ipv6 is protocol.cfg.login.use_ipv6


@pytest.mark.parametrize("use_custom", [False, True])
def test_android_protocols_pass_the_sign_api_base(use_custom):
    cfg = BotConfig(
        login={
            "uin": 123,
            "password": "pw",
            "protocol": "android_pad",
            "use_custom": use_custom,
            "signer_url": "https://sign.example.com",
            "signer_token": "tok",
        }
    )
    protocol = HiroProtocol(cfg, Adapter(impls=[]))
    assert protocol.hiro._sign_url == "https://tok@sign.example.com"
