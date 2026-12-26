import asyncio
import time
import traceback
from collections.abc import Callable, Coroutine
from typing import Any, Literal, NoReturn, cast

from hiro import Client, Hiro
from hiro.client.events import BaseEvent

from ..config import BotConfig
from ..hyperogger import Logger
from ..onebot import Adapter as OneBotAdapter
from ..onebot import events as onebot_events
from ..utils.android_protocol import install as install_android_protocol
from ..utils.android_sign import make_android_sign_provider
from ..utils.infomgr import info_mgr
from ..utils.sign_provider import SignFactory, load_sign_provider
from .handle import HiroEventHandler
from .impl import HiroImpl

logger = Logger.fetch("hirocorebot").name_custom("hirocorebot.protocol")
HiroEvent = type[BaseEvent]
HiroHandler = Callable[["HiroProtocol", Client, HiroEvent], Coroutine[Any, Any, None]]


class HiroProtocol:
    def __init__(self, cfg: BotConfig, onebot_adapter: OneBotAdapter):
        self.cfg = cfg
        self.adapter = onebot_adapter
        if hasattr(self.adapter, "connector"):
            self.adapter.connector.self_id = cfg.login.uin
        self.status = onebot_events.BotStatus(online=False, good=True)
        self._disable_sent = False
        self._tasks: list[asyncio.Task[None]] = []
        if cfg.login.protocol.startswith("android"):
            install_android_protocol()
        self._sign_provider = self._load_sign_provider()
        self.hiro = self._build_hiro()

        self.hiro.log.set_level("DEBUG")

        self.impl = HiroImpl(self.adapter, self.hiro, self, api_workers=self.cfg.api_workers)
        self.handler = HiroEventHandler(self.adapter, self.hiro, self)

        self._relog_ev = asyncio.Event()

    def _load_sign_provider(self) -> SignFactory | None:
        if not self.cfg.login.use_custom_sign_provider:
            return None
        return load_sign_provider(self.cfg.login.sign_provider_path, self.cfg.login.sign_provider_entry)

    def _build_hiro(self) -> Hiro:
        is_android = self.cfg.login.protocol.startswith("android")
        protocol = "custom" if self.cfg.login.use_custom else self.cfg.login.protocol
        # Android signers append /sign, /energy and /get_tlv553 to the base url themselves.
        sign_path = "/sign" if is_android else "/api/sign/sec-sign"
        signer_url = self.cfg.login.signer_url.rstrip("/") if is_android else self.cfg.login.signer_url
        holder: dict[str, Hiro] = {}
        sign_provider = self._sign_provider
        if sign_provider is None and is_android:
            sign_provider = make_android_sign_provider(
                self.cfg.login.signer_url, self.cfg.login.signer_token, self.cfg.login.protocol, holder
            )
        hiro = Hiro(
            self.cfg.login.uin,
            protocol,
            (signer_url + sign_path)
            .replace("https://", f"https://{self.cfg.login.signer_token}@")
            .replace("http://", f"http://{self.cfg.login.signer_token}@"),
            custom_protocol_path=self.cfg.login.appinfo_path,
            use_ipv6=self.cfg.login.use_ipv6,
            use_optimum=self.cfg.login.use_optimum,
            fetch_appinfo=self.cfg.login.fetch_appinfo,
            custom_sign_provider=cast(Any, sign_provider),
        )
        holder["hiro"] = hiro

        password = self.cfg.login.password
        if password:

            async def login_with_password(client: Client) -> bool:
                if hiro.im.sig_info.d2:
                    if not await client.register():
                        return await client.login(password)
                    return True
                return await client.login(password)

            hiro.login = login_with_password

        return hiro

    def _subscribe(self) -> None:
        self.impl.subscribe()
        self.handler.subscribe()

    async def watchdog_svc(self) -> None:
        while True:
            last = self.handler.last_handled
            await asyncio.sleep(60 * 10)
            if last == self.handler.last_handled:
                self.relog()

    def relog(self) -> None:
        self._relog_ev.set()

    async def _re_log(self, delay: float = 10.0) -> None:
        self.set_online(False)
        client = getattr(self.hiro, "client", None)
        if client is not None:
            # noinspection PyProtectedMember
            client._task_clear()
        del self.hiro
        self.hiro = self._build_hiro()

        self.hiro.log.set_level("DEBUG")

        self.impl.hiro = self.hiro
        self.handler.hiro = self.hiro
        self.handler.last_handled = time.time()
        self._subscribe()

        self._relog_ev.clear()
        await asyncio.sleep(delay)

    def set_online(self, online: bool) -> None:
        self.status = onebot_events.BotStatus(online=online, good=self.status.good)

    def _self_id(self) -> int:
        client = getattr(self.hiro, "client", None)
        if client is not None:
            uin = getattr(client, "uin", 0)
            if uin:
                return uin
        return getattr(self.hiro, "uin", 0)

    async def emit_lifecycle(self, sub_type: Literal["enable", "disable", "connect"]) -> None:
        if sub_type == "disable":
            if self._disable_sent:
                return
            self._disable_sent = True
        elif sub_type == "connect":
            self.set_online(True)
        try:
            await self.adapter.trigger(
                onebot_events.LifecycleEvent(time=round(time.time()), self_id=self._self_id(), sub_type=sub_type)
            )
        except Exception as e:  # noinspection PyBroadException
            logger.error(f"lifecycle[{sub_type}] failed: {e!r}")

    async def _cancel_tasks(self) -> None:
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

    async def _run_hiro(self) -> KeyboardInterrupt | None:
        # Prevent KeyboardInterrupt in a child Task from bypassing asyncio.wait and finally cleanup.
        try:
            await self.hiro.run()
        except KeyboardInterrupt as exc:
            return exc
        return None

    async def run(self, *, relog_delay: float = 10.0) -> None:
        self._subscribe()

        try:
            await info_mgr.init()
            await self.adapter.setup()
            self._tasks = [
                asyncio.create_task(self.adapter.cycle()),
                asyncio.create_task(self.impl.api_service()),
            ]
            if self.cfg.heartbeat.enabled:
                self._tasks.append(asyncio.create_task(self.heartbeat()))
            if self.cfg.login.setup_watchdog:
                self._tasks.append(asyncio.create_task(self.watchdog_svc()))
            await self.emit_lifecycle("enable")
            while True:
                hiro = asyncio.create_task(self._run_hiro())
                relog = asyncio.create_task(self._relog_ev.wait())
                try:
                    done, _ = await asyncio.wait(
                        (hiro, relog),
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                finally:
                    for task in (hiro, relog):
                        if not task.done():
                            task.cancel()
                    await asyncio.gather(hiro, relog, return_exceptions=True)

                if hiro in done:
                    interrupt = hiro.result()
                    if interrupt is not None:
                        raise interrupt
                    break

                await self._re_log(relog_delay)
        except (KeyboardInterrupt, asyncio.exceptions.CancelledError):
            client = getattr(self.hiro, "client", None)
            if client is not None:
                # noinspection PyProtectedMember
                client._task_clear()
            logger.info("Program exited by user")
        else:
            logger.info("Program exited normally")
        finally:
            await self.emit_lifecycle("disable")
            await self._cancel_tasks()
            await self.adapter.close()
            await info_mgr.close()

    async def heartbeat(self) -> NoReturn:
        while True:
            await asyncio.sleep(self.cfg.heartbeat.interval / 1000)
            try:
                await self.adapter.trigger(
                    onebot_events.HeartbeatEvent(
                        interval=self.cfg.heartbeat.interval,
                        self_id=self._self_id(),
                        status=self.status.model_copy(deep=True),
                        time=round(time.time()),
                    )
                )
            except Exception as e:  # noinspection PyBroadException
                logger.error(repr(e))
                logger.error(traceback.format_exc())
