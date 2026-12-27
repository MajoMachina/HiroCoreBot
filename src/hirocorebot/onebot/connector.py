import asyncio
import hashlib
import hmac
import json
import uuid
from contextlib import suppress
from typing import TYPE_CHECKING, Literal, Self
from urllib.parse import urlparse

import httpx
import websockets
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from uvicorn import Config as UvicornConfig
from uvicorn import Server as UvicornServer
from websockets.asyncio.client import ClientConnection

from ..config import AdapterConfig, ForwardWebsocketConfig, HTTPConfig, HTTPPostConfig, ReverseWebsocketConfig
from ..hyperogger import Logger

if TYPE_CHECKING:
    from . import Adapter as OneBotAdapter

logger = Logger.fetch("hirocorebot").name_custom("hirocorebot.onebot.connector")

ReverseRole = Literal["API", "Event", "Universal"]


def _listen_address(url: str) -> tuple[str, int]:
    parsed = urlparse(url)
    if parsed.hostname is None or parsed.port is None:
        raise ValueError(f"连接地址无效, 需要包含 host 和端口, 例如 ws://127.0.0.1:5004: {url!r}")
    return parsed.hostname, parsed.port


def _convert_str(value: object) -> object:
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except ValueError:
        return value


class Connector:
    def __init__(
        self,
        adapter: "OneBotAdapter",
        impls: list[AdapterConfig],
        access_token: str = "",
    ):
        self.adapter = adapter
        self.impls = impls
        self.access_token = access_token
        for i in impls:
            if isinstance(i, (ForwardWebsocketConfig, HTTPConfig)):
                _listen_address(i.url)
        self.self_id: int = 0
        self.forward_app: FastAPI | None = None
        self.http_app: FastAPI | None = None
        self.received: asyncio.Queue[str] = asyncio.Queue()
        self.active_websocket_servers: dict[Literal["root", "api", "event"], WebSocket] = dict()
        self.forward_send_timeout = 2.0
        self._servers: list[UvicornServer] = []
        self._ws_send_locks: dict[int, asyncio.Lock] = {}
        self._reverse_ws: dict[ReverseRole, ClientConnection | None] = {
            "API": None,
            "Event": None,
            "Universal": None,
        }
        self._reverse_ws_tasks: list[asyncio.Task[None]] = []
        self._http_post: HTTPPostConfig | None = None
        self._http_post_client: httpx.AsyncClient | None = None

    async def setup(self) -> Self:
        for i in self.impls:
            match i.type:
                case "HTTP":
                    await self.set_http(i)
                case "HTTPPost":
                    await self.set_http_post(i)
                case "ForwardWebSocket":
                    await self.set_forward_websocket(i)
                case "ReverseWebSocket":
                    await self.set_reverse_websocket(i)
                case _:
                    raise RuntimeError(f"Unknown implementation: {i}")
        return self

    async def close(self) -> None:
        for server in self._servers:
            server.should_exit = True
        for task in self._reverse_ws_tasks:
            task.cancel()
        for socket in self.active_websocket_servers.values():
            if socket.client_state != socket.client_state.DISCONNECTED:
                await socket.close()
        self._ws_send_locks.clear()
        if self._http_post_client is not None:
            await self._http_post_client.aclose()
            self._http_post_client = None

    def _ws_authorized(self, websocket: WebSocket) -> bool:
        if not self.access_token:
            return True
        return (
            websocket.headers.get("authorization") == f"Bearer {self.access_token}"
            or websocket.query_params.get("access_token") == self.access_token
        )

    async def _register_websocket(self, key: Literal["root", "api", "event"], websocket: WebSocket) -> None:
        old = self.active_websocket_servers.get(key)
        if old is not None and old is not websocket:
            with suppress(Exception):
                await old.close()
            self._ws_send_locks.pop(id(old), None)
        self.active_websocket_servers[key] = websocket

    def _unregister_websocket(self, key: Literal["root", "api", "event"], websocket: WebSocket) -> None:
        if self.active_websocket_servers.get(key) is websocket:
            self.active_websocket_servers.pop(key, None)
            self._ws_send_locks.pop(id(websocket), None)

    async def set_http(self, _cfg: HTTPConfig, *, timeout: float = 30.0) -> None:
        self.http_app = FastAPI()

        @self.http_app.api_route("/{action:path}", methods=["GET", "POST"])
        async def http_endpoint(request: Request, action: str):
            if self.access_token:
                auth = request.headers.get("authorization", "")
                authorized = (
                    auth == f"Bearer {self.access_token}"
                    or request.query_params.get("access_token") == self.access_token
                )
                if not authorized:
                    if not auth and "access_token" not in request.query_params:
                        return JSONResponse({"status": "failed", "retcode": 1401, "data": None, "echo": None}, 401)
                    return JSONResponse({"status": "failed", "retcode": 1403, "data": None, "echo": None}, 403)
            if action not in self.adapter.api_actions:
                return JSONResponse({"status": "failed", "retcode": 1404, "data": None, "echo": None}, 404)
            content_type = request.headers.get("content-type", "")
            params: dict = {}
            if request.method == "POST" and content_type:
                if "application/json" in content_type:
                    try:
                        body = await request.json()
                    except ValueError:
                        return JSONResponse({"status": "failed", "retcode": 1400, "data": None, "echo": None}, 400)
                    if not isinstance(body, dict):
                        return JSONResponse({"status": "failed", "retcode": 1400, "data": None, "echo": None}, 400)
                    params.update(body)
                elif "application/x-www-form-urlencoded" in content_type:
                    params.update({k: _convert_str(v) for k, v in (await request.form()).items()})
                else:
                    return JSONResponse({"status": "failed", "retcode": 1400, "data": None, "echo": None}, 406)
            params.update({k: _convert_str(v) for k, v in request.query_params.items()})
            params.pop("access_token", None)
            user_echo = params.pop("echo", None)
            req_echo = f"e{uuid.uuid4().hex[:8]}"
            future = self.adapter.register_awaiter(req_echo)
            try:
                await self.received.put(json.dumps({"action": action, "params": params, "echo": req_echo}))
                try:
                    rsp = await asyncio.wait_for(future, timeout=timeout)
                except TimeoutError:
                    return JSONResponse({"status": "failed", "retcode": 1, "data": None, "echo": user_echo}, 503)
            finally:
                self.adapter.unregister_awaiter(req_echo, future)
            payload = rsp.model_dump()
            payload["echo"] = user_echo
            return JSONResponse(payload, 404 if rsp.retcode == 1404 else 200)

    async def set_http_post(self, cfg: HTTPPostConfig) -> None:
        self._http_post = cfg
        if self._http_post_client is None:
            self._http_post_client = httpx.AsyncClient()

    async def set_forward_websocket(self, _cfg: ForwardWebsocketConfig) -> None:
        self.forward_app = FastAPI()

        @self.forward_app.websocket("/")
        async def websocket_endpoint(websocket: WebSocket):
            if not self._ws_authorized(websocket):
                await websocket.close(code=1008)
                return
            await websocket.accept()
            await self._register_websocket("root", websocket)
            try:
                while True:
                    await self.received.put(await websocket.receive_text())
            except (WebSocketDisconnect, RuntimeError):
                logger.error("Connection lost")
                self._unregister_websocket("root", websocket)

        @self.forward_app.websocket("/api")
        @self.forward_app.websocket("/api/")
        async def api_endpoint(websocket: WebSocket):
            if not self._ws_authorized(websocket):
                await websocket.close(code=1008)
                return
            await websocket.accept()
            await self._register_websocket("api", websocket)
            try:
                while True:
                    await self.received.put(await websocket.receive_text())
            except (WebSocketDisconnect, RuntimeError):
                logger.error("Connection lost")
                self._unregister_websocket("api", websocket)

        @self.forward_app.websocket("/event")
        @self.forward_app.websocket("/event/")
        async def event_endpoint(websocket: WebSocket):
            if not self._ws_authorized(websocket):
                await websocket.close(code=1008)
                return
            await websocket.accept()
            await self._register_websocket("event", websocket)
            try:
                while True:
                    await websocket.receive_text()
            except (WebSocketDisconnect, RuntimeError):
                logger.error("Connection lost")
                self._unregister_websocket("event", websocket)

    async def set_reverse_websocket(self, cfg: ReverseWebsocketConfig) -> None:
        api_url = cfg.api_url or cfg.url
        event_url = cfg.event_url or cfg.url
        interval = cfg.reconnect_interval / 1000

        async def run_client(url: str, role: ReverseRole, *, consume: bool) -> None:
            while True:
                headers = {"X-Client-Role": role, "X-Self-ID": str(self.self_id)}
                if self.access_token:
                    headers["Authorization"] = f"Bearer {self.access_token}"
                try:
                    async with websockets.connect(url, additional_headers=headers) as ws:
                        self._reverse_ws[role] = ws
                        if consume:
                            async for raw in ws:
                                await self.received.put(raw.decode() if isinstance(raw, bytes) else raw)
                        else:
                            await ws.wait_closed()
                except Exception as e:  # noinspection PyBroadException
                    logger.warning(f"ReverseWS[{role}] failed to connect: {e!r}")
                finally:
                    ws = self._reverse_ws.get(role)
                    if ws is not None:
                        self._ws_send_locks.pop(id(ws), None)
                    self._reverse_ws[role] = None
                await asyncio.sleep(interval)

        if cfg.use_universal_client:
            self._reverse_ws_tasks.append(asyncio.create_task(run_client(api_url, "Universal", consume=True)))
        else:
            self._reverse_ws_tasks.append(asyncio.create_task(run_client(api_url, "API", consume=True)))
            self._reverse_ws_tasks.append(asyncio.create_task(run_client(event_url, "Event", consume=False)))

    async def run(self) -> None:
        tasks: list[asyncio.Task[None]] = [*self._reverse_ws_tasks]
        for i in self.impls:
            app = None
            if isinstance(i, ForwardWebsocketConfig):
                app = self.forward_app
            elif isinstance(i, HTTPConfig):
                app = self.http_app
            if app is None:
                continue
            host, port = _listen_address(i.url)
            server = UvicornServer(UvicornConfig(app, host=host, port=port, log_config=None))
            self._servers.append(server)
            tasks.append(asyncio.create_task(server.serve()))
        if tasks:
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for r in results:
                if isinstance(r, BaseException) and not isinstance(r, asyncio.CancelledError):
                    logger.error(f"Connector subtask error: {r!r}")
        else:
            await asyncio.Event().wait()

    async def _send_reverse_ws(self, data: str, *roles: ReverseRole) -> None:
        for role in roles:
            ws = self._reverse_ws.get(role)
            if ws is None:
                continue
            with suppress(Exception):
                async with self._ws_send_locks.setdefault(id(ws), asyncio.Lock()):
                    await ws.send(data)

    async def report(self, data: str) -> None:
        logger.trace(f"API report: {data}")
        await self._send_reverse_ws(data, "API", "Universal")
        for key in ("root", "api"):
            socket = self.active_websocket_servers.get(key)
            if socket is None or socket.client_state == socket.client_state.DISCONNECTED:
                continue
            await self._forward_websocket_push(socket, data)

    async def trigger(self, data: str, *, timeout: float = 10.0) -> None:
        logger.trace(f"Event trigger: {data}")
        tasks: list[asyncio.Task[None]] = []
        if self._http_post is not None:
            tasks.append(asyncio.create_task(self._http_post_push(data)))
        if self._reverse_ws["Event"] is not None or self._reverse_ws["Universal"] is not None:
            tasks.append(asyncio.create_task(self._send_reverse_ws(data, "Event", "Universal")))
        for key in ("root", "event"):
            socket = self.active_websocket_servers.get(key)
            if socket is None or socket.client_state == socket.client_state.DISCONNECTED:
                continue
            tasks.append(asyncio.create_task(self._forward_websocket_push(socket, data)))
        if not tasks:
            return

        done: set[asyncio.Task[None]] = set()
        pending: set[asyncio.Task[None]] = set(tasks)
        try:
            done, pending = await asyncio.wait(tasks, timeout=timeout)
            if pending:
                logger.warning("event trigger timed out, giving up")
        finally:
            if pending:
                for task in pending:
                    if not task.done():
                        task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            if not task.cancelled() and (exc := task.exception()) is not None:
                logger.warning(f"event trigger task failed: {exc!r}")

    async def _forward_websocket_push(self, socket: WebSocket, data: str) -> None:
        async def send() -> None:
            async with self._ws_send_locks.setdefault(id(socket), asyncio.Lock()):
                await socket.send_text(data)

        with suppress(Exception):
            await asyncio.wait_for(send(), timeout=self.forward_send_timeout)

    async def _http_post_push(self, data: str) -> None:
        cfg = self._http_post
        assert cfg is not None
        headers = {"Content-Type": "application/json", "X-Self-ID": str(self.self_id)}
        if cfg.secret:
            sig = hmac.new(cfg.secret.encode(), data.encode(), hashlib.sha1).hexdigest()
            headers["X-Signature"] = f"sha1={sig}"
        try:
            timeout = None if cfg.timeout == 0 else cfg.timeout
            assert self._http_post_client is not None
            rsp = await self._http_post_client.post(cfg.url, content=data, headers=headers, timeout=timeout)
            if rsp.text:
                logger.trace(f"Webhook response: {rsp.text}")
        except Exception as e:  # noinspection PyBroadException
            logger.warning(f"Webhook push failed: {e!r}")
