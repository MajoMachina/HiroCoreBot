import os
from hashlib import md5

from hiro.client.packet import PacketBuilder
from hiro.client.wtlogin.tlv.android import AndroidTlvBuilder as _BaseTlvBuilder
from hiro.info import AppInfo
from hiro.utils.crypto.tea import qqtea_encrypt
from hiro.utils.operator import timestamp


class AndroidTlvBuilder(_BaseTlvBuilder):
    """hiro-qq's Android TLVs with the three that differ from LagrangeV2 replaced."""

    @staticmethod
    def t106_android(app_info: AppInfo, uin: int, password_md5: bytes, guid: bytes, tgtgt_key: bytes) -> bytes:
        # LagrangeV2 writes a 64-bit uin and no inner length prefix.
        key = md5(password_md5 + bytes(4) + uin.to_bytes(4, "big")).digest()
        plain = (
            PacketBuilder()
            .write_u16(4)
            .write_u32(int.from_bytes(os.urandom(4), "big"))
            .write_u32(app_info.pt_os_version)
            .write_u32(app_info.app_id)
            .write_u32(app_info.app_client_version)
            .write_u64(uin)
            .write_u32(timestamp())
            .write_u32(0)
            .write_u8(1)
            .write_bytes(password_md5)
            .write_bytes(tgtgt_key)
            .write_u32(0)
            .write_u8(1)
            .write_bytes(guid)
            .write_u32(app_info.sub_app_id)
            .write_u32(1)
            .write_string(str(uin), "u16", False)
            .write_u16(0)
            .pack()
        )
        return PacketBuilder().write_bytes(qqtea_encrypt(plain, key)).pack(0x106)

    @staticmethod
    def t116_android(sub_sigmap: int, misc_bitmap: int) -> bytes:
        return PacketBuilder().write_u8(0).write_u32(misc_bitmap).write_u32(sub_sigmap).write_u8(0).pack(0x116)

    @staticmethod
    def t128(app_info_os: str, device_guid: bytes) -> bytes:
        return (
            PacketBuilder()
            .write_u16(0)
            .write_u8(0)
            .write_u8(0)
            .write_u8(0)
            .write_u32(0)
            .write_string(app_info_os, "u16", False)
            .write_bytes(device_guid, "u16", False)
            .write_string("", "u16", False)
            .pack(0x128)
        )
