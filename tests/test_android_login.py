import asyncio
import struct
from types import SimpleNamespace
from typing import Any, cast

import hiro.client.wtlogin.oicq as oicq
import pytest
from hiro.client.packet import PacketBuilder
from hiro.info.app import app_list
from hiro.info.device import DeviceInfo
from hiro.utils.crypto.ecdh import ecdh
from hiro.utils.crypto.ecdh.curve import CURVE
from hiro.utils.crypto.ecdh.ecdh import ECDHProvider
from hiro.utils.crypto.tea import qqtea_decrypt, qqtea_encrypt
from hiro.utils.httpcat import HttpCat

from hirocorebot.config import BotConfig
from hirocorebot.onebot import Adapter
from hirocorebot.protocol import HiroProtocol
from hirocorebot.utils import android_protocol as ap
from hirocorebot.utils.android_sign import AndroidSignProvider

UIN = 1234567890
GUID = bytes.fromhex("0123456789abcdef0123456789abcdef")
APP = app_list["android_pad"]
DEVICE = DeviceInfo(
    guid=GUID.hex(),
    device_name="device",
    system_kernel="x",
    kernel_version="1",
    android_id="0123456789ABCDEF",
    qimei="",
)


def read_blob(buf: bytes, offset: list[int]) -> bytes:
    length = struct.unpack_from(">I", buf, offset[0])[0]
    value = buf[offset[0] + 4 : offset[0] + length]
    offset[0] += length
    return value


def proto_fields(data: bytes) -> list[tuple[int, Any]]:
    fields, i = [], 0

    def varint() -> int:
        nonlocal i
        value = shift = 0
        while True:
            byte = data[i]
            i += 1
            value |= (byte & 0x7F) << shift
            shift += 7
            if not byte & 0x80:
                return value

    while i < len(data):
        tag = varint()
        if tag & 7 == 0:
            fields.append((tag >> 3, varint()))
        else:
            fields.append((tag >> 3, data[i + 1 : i + 1 + data[i]]))
            i += 1 + data[i]
    return fields


def test_android_send_writes_tlv_count(monkeypatch):
    bodies = []
    monkeypatch.setattr(ap, "build_login_packet_android", lambda uin, cmd, app, body: bodies.append(body))
    monkeypatch.setattr(oicq, "decode_login_response_state", lambda data, sig: (0, {}))

    async def send(cmd, body, **kwargs):
        return SimpleNamespace(data=b"")

    client = SimpleNamespace(uin=UIN, app_info=APP, _sig=None, send_uni_packet=send)
    asyncio.run(ap._android_send(client, 0x09, [b"\x00\x01\x00\x00", b"\x00\x02\x00\x00"]))

    assert bodies[0].hex() == "000900020001000000020000"


def test_login_packet_header_matches_lagrangev2():
    packet = ap.build_login_packet_android(UIN, "wtlogin.login", APP, b"")

    assert packet[0] == 2
    assert packet[3:13].hex() == "1f4108100000" + struct.pack(">I", UIN).hex()
    assert packet[19] == 2
    assert packet[30:46] == bytes(16)


def test_uni_packet_header_for_android():
    sign = {"sign": "ab" * 32, "token": "", "extra": ""}
    packet = ap.build_uni_packet_android(
        UIN, 5, "wtlogin.login", sign, APP, DEVICE, SimpleNamespace(uid="", tgt=b"", d2=b"", d2_key=bytes(16)), b""
    )

    offset = [9]
    read_blob(packet, offset)
    offset[0] += 1 + struct.unpack_from(">I", packet, offset[0] + 1)[0]
    plain = qqtea_decrypt(packet[offset[0] :], bytes(16))
    assert plain is not None
    head_len = struct.unpack_from(">I", plain, 0)[0]
    head = plain[4:head_len]
    i = [24]

    assert read_blob(head, i) == b""
    assert read_blob(head, i) == b"wtlogin.login"
    read_blob(head, i)
    assert read_blob(head, i) == GUID.hex().encode()
    i[0] += 4
    n = struct.unpack_from(">H", head, i[0])[0]
    assert head[i[0] + 2 : i[0] + n] == APP.current_version.encode()
    i[0] += n

    proto = read_blob(head, i)
    assert [number for number, _ in proto_fields(proto)] == [15, 16, 21, 24, 26]
    assert [number for number, _ in proto_fields(proto_fields(proto)[3][1])] == [1]


def test_pc_packets_keep_hiro_builders(monkeypatch):
    ap.install()
    sentinel = object()
    monkeypatch.setattr(ap, "_original_build_uni_packet", lambda *args: sentinel)
    monkeypatch.setattr(ap, "_original_build_login_packet", lambda *args: sentinel)
    linux = app_list["linux"]

    assert ap.build_uni_packet_android(UIN, 1, "cmd", {}, linux, DEVICE, None, b"") is sentinel
    assert ap.build_login_packet_android(UIN, "wtlogin.login", linux, b"") is sentinel


def test_alive_packet_layout():
    packet = ap._build_alive_packet(UIN, 77, SimpleNamespace(uid=""))

    assert struct.unpack_from(">I", packet, 4)[0] == 13
    assert struct.unpack_from(">I", packet, 9)[0] == 77
    offset = [14]
    read_blob(packet, offset)
    head = read_blob(packet, offset)
    assert read_blob(head, [0]).decode() == "Heartbeat.Alive"
    assert packet[offset[0] :] == b"\x00\x00\x00\x08\x00\x00\x00\x04"


def test_oicq_body_encrypt_type_4():
    server = ECDHProvider(CURVE["secp192k1"])
    server_public = server.pack_public(True)
    share = server.key_exchange(ecdh["secp192k1"].public_key, True)
    raw = struct.pack(">H", len(server_public)) + server_public + qqtea_encrypt(b"payload", share)
    body = (
        b"\x02" + bytes(12) + struct.pack("!H", 4) + b"\x00" + qqtea_encrypt(raw, ecdh["secp192k1"].share_key) + b"\x03"
    )

    assert ap._make_sso_parsers()[1](body) == b"payload"


def test_sso_frame_compress_type_4():
    def frame(compress: int) -> bytes:
        return (
            PacketBuilder()
            .write_u32(0)
            .write_u32(1)
            .write_u32(0)
            .write_bytes(b"", "u32")
            .write_string("wtlogin.login", "u32")
            .write_bytes(b"", "u32")
            .write_u32(compress)
            .write_bytes(b"", "u32", False)
            .write_bytes(b"payload", "u32", False)
            .pack()
        )

    parse = ap._make_sso_parsers()[0]
    assert parse(frame(4)).data == b"payload"
    assert parse(frame(0)).data == b"payload"
    with pytest.raises(TypeError):
        parse(frame(7))


def test_android_login_sends_lagrangev2_tlv_order():
    seen = []

    async def blob(_data):
        return b"\x00" * 8

    async def send(cmd, tlvs):
        seen.append((cmd, [int.from_bytes(tlv[:2], "big") for tlv in tlvs]))
        return 0, {}

    client = SimpleNamespace(
        app_info=APP,
        device_info=DEVICE,
        uin=UIN,
        _sig=SimpleNamespace(),
        _android_energy=blob,
        _android_attach=blob,
        _android_send=send,
        _handle_android_state=lambda state, tlvs: state,
    )
    asyncio.run(ap._android_password_login(client, b"\x00" * 16))

    cmd, tags = seen[0]
    assert cmd == 0x09
    assert tags == [
        0x18,
        0x1,
        0x106,
        0x116,
        0x100,
        0x107,
        0x142,
        0x144,
        0x145,
        0x147,
        0x154,
        0x141,
        0x8,
        0x511,
        0x187,
        0x188,
        0x191,
        0x177,
        0x516,
        0x521,
        0x525,
        0x544,
        0x545,
        0x548,
        0x553,
    ]


def test_android_protocol_installs_standard_signer():
    cfg = BotConfig(
        login={
            "uin": UIN,
            "password": "pw",
            "protocol": "android_pad",
            "signer_url": "http://127.0.0.1:8080/",
            "signer_token": "tok",
        }
    )
    protocol = HiroProtocol(cfg, Adapter(impls=[]))

    assert protocol.hiro._sign_url == "http://tok@127.0.0.1:8080/sign"
    provider = cast(Any, protocol.hiro._custom_sign_provider)(None, UIN, GUID.hex(), APP.qua)
    assert isinstance(provider, AndroidSignProvider)
    assert provider._base_url == "http://127.0.0.1:8080"
    assert provider._version == APP.pt_version


def test_android_signer_keeps_endpoints_siblings(monkeypatch):
    calls = []

    async def request(method, url, body=None, header=None, **kwargs):
        calls.append((method, url.rsplit("/", 1)[-1], (header or {}).get("Authorization")))
        return SimpleNamespace(code=200, json=lambda: {"code": 0, "data": {"sign": "ab", "token": "", "extra": ""}})

    monkeypatch.setattr(HttpCat, "request", staticmethod(request))
    provider = AndroidSignProvider("http://127.0.0.1:8080/", "tok", UIN, GUID.hex(), APP.qua, "android_pad", {})
    assert asyncio.run(provider("wtlogin.login", 1, b"\x00")) == {"sign": "ab", "token": "", "extra": ""}
    asyncio.run(provider.get_energy("810_9"))
    asyncio.run(provider.get_debug_xwid("810_9"))

    assert calls == [
        ("POST", "sign", "Bearer tok"),
        ("POST", "energy", "Bearer tok"),
        ("POST", "get_tlv553", "Bearer tok"),
    ]


def test_android_signer_falls_back_to_hiro_layout(monkeypatch):
    urls = []

    async def request(method, url, body=None, header=None, **kwargs):
        urls.append(url)
        legacy = url.startswith("http://127.0.0.1:8080/api/sign")
        return SimpleNamespace(
            code=200 if legacy else 404,
            body=b"",
            json=lambda: {"code": 0, "data": {"sign": "ab", "token": "", "extra": ""}},
        )

    monkeypatch.setattr(HttpCat, "request", staticmethod(request))
    provider = AndroidSignProvider("http://127.0.0.1:8080", "tok", UIN, GUID.hex(), APP.qua, "android_pad", {})
    assert asyncio.run(provider("wtlogin.login", 1, b"\x00"))["sign"] == "ab"
    assert asyncio.run(provider("wtlogin.login", 2, b"\x00"))["sign"] == "ab"
    asyncio.run(provider.get_energy("810_9"))

    assert urls == [
        "http://127.0.0.1:8080/sign",
        "http://127.0.0.1:8080/api/sign",
        "http://127.0.0.1:8080/api/sign",
        "http://127.0.0.1:8080/energy",
        "http://127.0.0.1:8080/api/sign/energy",
    ]
