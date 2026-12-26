"""Android OICQ login for hiro-qq, following LagrangeV2.

hiro-qq's Android path diverges from LagrangeV2 in a few places that make the
server ignore the login packet. Everything here is installed only when
``login.protocol`` is an Android one; PC protocols keep hiro-qq's own code.
"""

import hashlib
import os
import struct
from contextlib import suppress
from typing import Any

import hiro.client.base as base
import hiro.client.network as network
import hiro.client.wtlogin.oicq as oicq
import hiro.client.wtlogin.sso as sso
from hiro.client.client import Client
from hiro.client.packet import PacketBuilder
from hiro.client.wtlogin.tlv.android import generate_tlv548
from hiro.utils.binary.protobuf import proto_encode
from hiro.utils.crypto.ecdh import ecdh
from hiro.utils.crypto.tea import qqtea_decrypt, qqtea_encrypt

from .android_tlv import AndroidTlvBuilder as Tlv

_original_login: Any = None
_original_build_uni_packet: Any = None
_original_build_login_packet: Any = None


def _is_android(app_info: Any) -> bool:
    return app_info is not None and app_info.os.casefold() == "android"


def _build_alive_packet(uin: int, seq: int, sig_info: Any) -> bytes:
    head = {15: f"01-{os.urandom(16).hex()}-{os.urandom(8).hex()}-01", 16: sig_info.uid, 21: 32, 26: 100}
    sso_head = (
        PacketBuilder()
        .write_string("Heartbeat.Alive", "u32")
        .write_bytes(b"", "u32")
        .write_bytes(proto_encode(head), "u32")
        .pack()
    )
    body = PacketBuilder().write_bytes(sso_head, "u32").write_bytes(b"\x00\x00\x00\x04", "u32").pack()
    service = (
        PacketBuilder()
        .write_u32(13)
        .write_u8(0)
        .write_u32(seq)
        .write_u8(0)
        .write_string(str(uin), "u32")
        .write_bytes(body)
        .pack()
    )
    return PacketBuilder().write_bytes(service, "u32").pack()


def build_uni_packet_android(
    uin: int,
    seq: int,
    cmd: str,
    sign: dict,
    app_info: Any,
    device_info: Any,
    sig_info: Any,
    body: bytes,
    msg_type: int | None = None,
) -> bytes:
    if not _is_android(app_info):
        return _original_build_uni_packet(uin, seq, cmd, sign, app_info, device_info, sig_info, body, msg_type)

    # LagrangeV2 puts the GUID in the SSO header as a hex string and leaves out an empty secure info.
    head: dict[int, Any] = {15: f"01-{os.urandom(16).hex()}-{os.urandom(8).hex()}-01", 16: sig_info.uid}
    head[21] = 0 if msg_type == 0 else 32
    if sign:
        secure = {1: bytes.fromhex(sign["sign"])}
        if sign.get("token"):
            secure[2] = bytes.fromhex(sign["token"])
        if sign.get("extra"):
            secure[3] = bytes.fromhex(sign["extra"])
        head[24] = secure
    head[26] = 100

    sso_header = (
        PacketBuilder()
        .write_u32(seq)
        .write_u32(app_info.sub_app_id)
        .write_u32(2052)
        .write_bytes(bytes.fromhex("020000000000000000000000"))
        .write_bytes(sig_info.tgt, "u32")
        .write_string(cmd, "u32")
        .write_bytes(b"", "u32")
        .write_string(device_info.guid.lower(), "u32")
        .write_bytes(b"", "u32")
        .write_string(app_info.current_version, "u16")
        .write_bytes(proto_encode(head), "u32")
        .pack()
    )
    sso_packet = PacketBuilder().write_bytes(sso_header, "u32").write_bytes(body, "u32").pack()
    encrypted = qqtea_encrypt(sso_packet, sig_info.d2_key)
    service = (
        PacketBuilder()
        .write_u32(12)
        .write_u8(1 if sig_info.d2 else 2)
        .write_bytes(sig_info.d2, "u32")
        .write_u8(0)
        .write_string(str(uin), "u32")
        .write_bytes(encrypted)
        .pack()
    )
    return PacketBuilder().write_bytes(service, "u32").pack()


def build_login_packet_android(uin: int, cmd: str, app_info: Any, body: bytes) -> bytes:
    if not _is_android(app_info):
        return _original_build_login_packet(uin, cmd, app_info, body)

    public_key = ecdh["secp192k1"].public_key
    frame_body = (
        PacketBuilder()
        .write_u16(8001)
        .write_u16(2064 if cmd == "wtlogin.login" else 2066)
        .write_u16(0)
        .write_u32(uin)
        .write_u8(3)
        .write_u8(135)
        .write_u32(0)
        .write_u8(2)
        .write_u16(0)
        .write_u16(app_info.app_client_version)
        .write_u32(0)
        .write_u8(1)
        .write_u8(1)
        .write_bytes(bytes(16))
        .write_u16(0x102)
        .write_u16(len(public_key))
        .write_bytes(public_key)
        .write_bytes(qqtea_encrypt(body, ecdh["secp192k1"].share_key))
        .write_u8(3)
        .pack()
    )
    return PacketBuilder().write_u8(2).write_u16(len(frame_body) + 3).write_bytes(frame_body).pack()


async def _android_send(self: Any, cmd: int, tlvs_list: list[bytes]) -> Any:
    # LagrangeV2 writes the TLV count after the command; without it the server drops the packet.
    body = PacketBuilder().write_u16(cmd).write_u16(len(tlvs_list))
    for tlv in tlvs_list:
        body.write_bytes(tlv)
    packet = await self.send_uni_packet(
        "wtlogin.login", build_login_packet_android(self.uin, "wtlogin.login", self.app_info, body.pack())
    )
    return oicq.decode_login_response_state(packet.data, self._sig)


async def _android_password_login(self: Any, md5_passwd: bytes) -> Any:
    app = self.app_info
    device = self.device_info
    tgtgt_key = os.urandom(16)
    self._sig.tgtgt = tgtgt_key
    energy = await self._android_energy("810_9")
    attach = await self._android_attach("810_9")
    android_id = device.android_id or hashlib.md5(device.guid.encode()).hexdigest()[:16]
    guid = bytes.fromhex(device.guid)

    state, tlvs = await self._android_send(
        0x09,
        [
            Tlv.t18_android(app, self.uin),
            Tlv.t1(self.uin),
            Tlv.t106_android(app, self.uin, md5_passwd, guid, tgtgt_key),
            Tlv.t116_android(app.sub_sigmap, app.misc_bitmap),
            Tlv.t100_android(app, app.main_sigmap),
            Tlv.t107_android(),
            Tlv.t142(app.package_name),
            Tlv.t144_report(app, device, tgtgt_key, android_id),
            Tlv.t145(guid),
            Tlv.t147_android(app),
            Tlv.t154(),
            Tlv.t141_android(),
            Tlv.t8(),
            Tlv.t511(),
            Tlv.t187(),
            Tlv.t188(android_id),
            Tlv.t191(0x82),
            Tlv.t177_android(app.wtlogin_sdk),
            Tlv.t516(),
            Tlv.t521_android(),
            Tlv.t525(),
            Tlv.t544(energy),
            Tlv.t545(device.qimei or ""),
            Tlv.t548(generate_tlv548()),
            Tlv.t553(attach),
        ],
    )
    return self._handle_android_state(state, tlvs)


def _android_common_tlvs(self: Any) -> list[bytes]:
    tlvs = [Tlv.t8()]
    if 0x104 in self._android_login_tlvs:
        tlvs.append(Tlv.t104(self._android_login_tlvs[0x104]))
    tlvs.append(Tlv.t116_android(self.app_info.sub_sigmap, self.app_info.misc_bitmap))
    if 0x174 in self._android_login_tlvs:
        tlvs.append(Tlv.t174(self._android_login_tlvs[0x174]))
    return tlvs


async def _submit_android_captcha(self: Any, ticket: str) -> Any:
    # LagrangeV2's 0x810_2 packet carries no 0x174.
    tlvs = [Tlv.t193(ticket.encode()), Tlv.t8()]
    if 0x104 in self._android_login_tlvs:
        tlvs.append(Tlv.t104(self._android_login_tlvs[0x104]))
    tlvs.append(Tlv.t116_android(self.app_info.sub_sigmap, self.app_info.misc_bitmap))
    if self._android_tlv547:
        tlvs.append(Tlv.t547(self._android_tlv547))
    tlvs.append(Tlv.t544(await self._android_energy("810_2")))
    tlvs.append(Tlv.t553(await self._android_attach("810_2")))
    state, rsp = await self._android_send(0x02, tlvs)
    return self._handle_android_state(state, rsp)


async def _login(self: Any, password: str = "", qrcode_path: str | None = None) -> bool:
    # LagrangeV2 keeps the connection alive with Heartbeat.Alive before an Android password login.
    if _is_android(self.app_info) and password and not self._sig.temp_pwd:
        with suppress(Exception):
            seq = self.get_seq()
            await self._network.send(_build_alive_packet(self.uin, seq, self._sig), wait_seq=seq, timeout=5)
    return await _original_login(self, password, qrcode_path)


def _make_sso_parsers() -> tuple[Any, Any]:
    parse_frame, parse_oicq_body = sso.parse_sso_frame, sso.parse_oicq_body

    def parse_oicq_body_android(buffer: bytes) -> bytes:
        # Encrypt type 4: the server sends a fresh public key and encrypts the body under its share key.
        if buffer[0] != 2 or struct.unpack("!H", buffer[13:15])[0] != 4:
            return parse_oicq_body(buffer)
        raw = qqtea_decrypt(buffer[16:-1], ecdh["secp192k1"].share_key)
        if raw is None:
            raise ValueError("Failed to decrypt OICQ body")
        pub_len = struct.unpack("!H", raw[:2])[0]
        decrypted = qqtea_decrypt(raw[2 + pub_len :], ecdh["secp192k1"].exchange(raw[2 : 2 + pub_len]))
        if decrypted is None:
            raise ValueError("Failed to decrypt OICQ body")
        return decrypted

    def parse_sso_frame_android(buffer: bytes, is_oicq_body: bool = False) -> Any:
        try:
            return parse_frame(buffer, is_oicq_body)
        except TypeError:
            # Compress type 4 is uncompressed too; rewrite it to 0 and let hiro-qq parse.
            offset = 12
            for _ in range(3):
                offset += struct.unpack_from(">I", buffer, offset)[0]
            if struct.unpack_from(">I", buffer, offset)[0] != 4:
                raise
            patched = bytearray(buffer)
            struct.pack_into(">I", patched, offset, 0)
            return parse_frame(bytes(patched), is_oicq_body)

    return parse_sso_frame_android, parse_oicq_body_android


def install() -> None:
    global _original_login, _original_build_uni_packet, _original_build_login_packet
    if _original_login is not None:
        return

    _original_build_uni_packet = base.build_uni_packet
    _original_build_login_packet = oicq.build_login_packet
    base.build_uni_packet = build_uni_packet_android
    base.build_login_packet = build_login_packet_android
    oicq.build_login_packet = build_login_packet_android

    base.BaseClient._android_send = _android_send
    base.BaseClient._android_password_login = _android_password_login
    base.BaseClient._android_common_tlvs = _android_common_tlvs
    base.BaseClient.submit_android_captcha = _submit_android_captcha

    parse_sso_frame, parse_oicq_body = _make_sso_parsers()
    sso.parse_sso_frame = parse_sso_frame
    sso.parse_oicq_body = parse_oicq_body
    network.parse_sso_frame = parse_sso_frame

    _original_login = Client.login
    Client.login = _login
