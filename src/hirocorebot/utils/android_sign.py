"""Android sign provider for the standard POST sign API.

hiro-qq's built-in Android signer nests everything under ``$BASE/api/sign``,
while the standard API keeps the three endpoints siblings under one base:
``$BASE/sign``, ``$BASE/energy`` and ``$BASE/get_tlv553``. Endpoints that 404
on the standard layout fall back to hiro-qq's, so services built for either
keep working.
"""

import asyncio
import json
import traceback
from typing import Any, cast

from hiro.info.app import AppInfo, app_list
from hiro.utils.httpcat import HttpCat
from hiro.utils.sign import SIGN_PKG_LIST

from ..hyperogger import Logger
from .sign_provider import SignFactory

logger = Logger.fetch("hirocorebot").name_custom("hirocorebot.utils.android_sign")


def _hex(value: object) -> bytes:
    while isinstance(value, dict):
        value = value.get("value") or value.get("data") or value.get("hex")
    if not isinstance(value, str) or not value:
        return b""
    try:
        return bytes.fromhex(value)
    except ValueError:
        return b""


class SignApiError(ConnectionError):
    pass


class AndroidSignProvider:
    def __init__(
        self,
        base_url: str,
        token: str,
        uin: int,
        guid: str,
        qua: str,
        protocol: str,
        hiro_holder: dict[str, Any],
    ):
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._uin = uin
        self._guid = guid
        self._qua = qua
        self._fallback = cast(AppInfo, app_list.get(protocol) or app_list["android_phone"])
        # hiro-qq builds the provider before the client, so the AppInfo in use
        # (which may come from the sign server) is only readable later on.
        self._hiro_holder = hiro_holder
        # Endpoints missing from the standard layout are then served under /api/sign, hiro-qq's own layout.
        self._legacy: set[str] = set()

    def _app_info(self) -> AppInfo | None:
        client = getattr(self._hiro_holder.get("hiro"), "client", None)
        info = getattr(client, "app_info", None)
        return info if isinstance(info, AppInfo) else None

    @property
    def _version(self) -> str:
        info = self._app_info()
        if info is not None and info.pt_version:
            return info.pt_version
        parts = self._qua.split("_")
        return parts[3] if len(parts) > 3 else self._fallback.pt_version

    @property
    def _sdk_version(self) -> str:
        info = self._app_info()
        return info.wtlogin_sdk if info is not None else self._fallback.wtlogin_sdk

    def _url(self, endpoint: str) -> str:
        if endpoint not in self._legacy:
            return f"{self._base_url}/{endpoint}"
        # hiro-qq's layout nests everything under /api/sign, the sign endpoint being that path itself.
        return f"{self._base_url}/api/sign" + ("" if endpoint == "sign" else f"/{endpoint}")

    async def _request(self, endpoint: str, params: dict[str, Any]) -> dict[str, Any]:
        headers = {"Content-Type": "application/json"}
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        body = json.dumps(params, separators=(",", ":")).encode()
        ret = await HttpCat.request("POST", self._url(endpoint), body=body, header=headers)
        if ret.code == 404 and endpoint not in self._legacy:
            self._legacy.add(endpoint)
            ret = await HttpCat.request("POST", self._url(endpoint), body=body, header=headers)
        if ret.code != 200:
            raise ConnectionError(ret.code, ret.body)
        data = ret.json()
        if data.get("code", 0) != 0:
            raise SignApiError(f"({data.get('code')}) {data.get('msg') or data.get('message')}")
        return data

    async def __call__(self, cmd: str, seq: int, buf: bytes) -> dict[str, str]:
        extra = ("OidbSvcTrpcTcp.0xfe1_2", "OidbSvcTrpcTcp.0xfe1_8", "OidbSvcTrpcTcp.0xe37_1700")
        if cmd not in SIGN_PKG_LIST and cmd not in extra:
            return {}
        params = {
            "uin": self._uin,
            "cmd": cmd,
            "buffer": buf.hex().lower(),
            "guid": self._guid.lower(),
            "seq": seq,
            "version": self._version,
            "qua": self._qua,
        }
        data = None
        for attempt in range(3):
            try:
                data = await self._request("sign", params)
                break
            except SignApiError as exc:
                logger.error(f"sign server returned error: {exc}")
                if attempt == 2:
                    return {}
            except Exception:
                logger.error(traceback.format_exc())
                if attempt == 2:
                    raise ConnectionError("Max retries exceeded") from None
            await asyncio.sleep(2**attempt)
        value = (data or {}).get("data") or (data or {}).get("value")
        if not isinstance(value, dict):
            logger.warning(f"unexpected sign response: {data}")
            return {}
        return {
            "sign": str(value.get("sign") or ""),
            "token": str(value.get("token") or ""),
            "extra": str(value.get("extra") or ""),
        }

    async def get_energy(self, data: str) -> bytes:
        try:
            rsp = await self._request(
                "energy",
                {
                    "uin": self._uin,
                    "data": data,
                    "guid": self._guid.upper(),
                    "ver": self._sdk_version,
                    "version": self._version,
                    "qua": self._qua,
                },
            )
            energy = _hex(rsp.get("value") or rsp.get("data"))
            if not energy:
                logger.warning(f"unexpected energy response: {rsp}")
            return energy
        except Exception:
            logger.error(f"get energy failed:\n{traceback.format_exc()}")
            return b""

    async def get_debug_xwid(self, data: str) -> bytes:
        try:
            rsp = await self._request(
                "get_tlv553",
                {
                    "uin": self._uin,
                    "data": data,
                    "guid": self._guid.upper(),
                    "version": self._version,
                    "qua": self._qua,
                },
            )
            attach = _hex(rsp.get("value") or rsp.get("data"))
            if not attach:
                logger.warning(f"unexpected tlv553 response: {rsp}")
            return attach
        except Exception:
            logger.error(f"get tlv553 failed:\n{traceback.format_exc()}")
            return b""


def make_android_sign_provider(base_url: str, token: str, protocol: str, hiro_holder: dict[str, Any]) -> SignFactory:
    def factory(_sign_url: str | None, uin: int, guid: str, qua: str) -> Any:
        return AndroidSignProvider(base_url, token, uin, guid, qua, protocol, hiro_holder)

    return factory
