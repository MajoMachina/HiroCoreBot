# OneBot 兼容范围

HiroCoreBot 主要实现 OneBot v11，另外带了一些 Lagrange.OneBot、go-cqhttp、NapCat 和 Overflow 扩展。

## API

| API | 支持状态 | 类型 |
|-----|----------|------|
| `send_private_msg` | ✅ | 标准 |
| `send_group_msg` | ✅ | 标准 |
| `send_msg` | ✅ | 标准 |
| `delete_msg` | ✅ | 标准 |
| `get_msg` | ✅ | 标准 |
| `get_forward_msg` | ✅ | 标准 |
| `send_like` | ✅ | 标准 |
| `set_group_kick` | ✅ | 标准 |
| `set_group_ban` | ✅ | 标准 |
| `set_group_whole_ban` | ✅ | 标准 |
| `set_group_admin` | ✅ | 标准 |
| `set_group_card` | ✅ | 标准 |
| `set_group_name` | ✅ | 标准 |
| `set_group_leave` | ✅ | 标准 |
| `set_group_special_title` | ✅ | 标准 |
| `set_friend_add_request` | ✅ | 标准 |
| `set_group_add_request` | ✅ | 标准 |
| `get_login_info` | ✅ | 标准 |
| `get_stranger_info` | ✅ | 标准 |
| `get_friend_list` | ✅ | 标准 |
| `get_group_info` | ✅ | 标准 |
| `get_group_list` | ✅ | 标准 |
| `get_group_member_info` | ✅ | 标准 |
| `get_group_member_list` | ✅ | 标准 |
| `get_cookies` | ✅ | 标准 |
| `get_csrf_token` | ✅ | 标准 |
| `get_status` | ✅ | 标准 |
| `get_version_info` | ✅ | 标准 |
| `send_group_forward_msg` | ✅ | 扩展 |
| `send_private_forward_msg` | ✅ | 扩展 |
| `send_poke` | ✅ | 扩展 |
| `group_reaction` | ✅ | 扩展 |
| `set_group_reaction` | ✅ | 扩展 |
| `set_group_sign` | ✅ | 扩展 |
| `send_group_sign` | ✅ | 扩展别名 |
| `set_essence_msg` | ✅ | 扩展 |
| `delete_essence_msg` | ✅ | 扩展 |
| `upload_group_file` | ✅ | 扩展 |
| `upload_private_file` | ✅ | 扩展 |
| `get_group_file_url` | ✅ | 扩展 |
| `get_private_file_url` | ✅ | 扩展 |

## 事件

| 事件 | 支持状态 | 类型 |
|------|----------|------|
| `message.private` | ✅ | 标准 |
| `message.group` | ✅ | 标准 |
| `notice.group_upload` | ✅ | 标准 |
| `notice.group_admin` | ✅ | 标准 |
| `notice.group_decrease` | ✅ | 标准 |
| `notice.group_increase` | ✅ | 标准 |
| `notice.group_ban` | ✅ | 标准 |
| `notice.friend_add` | ✅ | 标准 |
| `notice.group_recall` | ✅ | 标准 |
| `notice.friend_recall` | ✅ | 标准 |
| `notice.notify.poke` | ✅ | 标准 |
| `notice.notify.lucky_king` | Never | 标准 |
| `notice.notify.honor` | Never | 标准 |
| `request.friend` | ✅ | 标准 |
| `request.group` | ✅ | 标准 |
| `meta_event.lifecycle` | ✅ | 标准 |
| `meta_event.heartbeat` | ✅ | 标准 |
| `notice.friend_upload` | ✅ | 扩展 |
| `notice.reaction` | ✅ | 扩展 |
| `notice.group_msg_emoji_like` | ✅ | 扩展别名 |

`notice.group_msg_emoji_like` 通过 [`event_compatibility.reaction_event_type`](configuration.md#事件兼容) 切换启用。

## 消息段

| 消息段 | 支持状态 | 类型 |
|--------|----------|------|
| `text` | ✅ | 标准 |
| `at` | ✅ | 标准 |
| `reply` | ✅ | 标准 |
| `face` | ✅ | 标准 |
| `poke` | ✅ | 标准 |
| `node` | ✅ | 标准 |
| `forward` | ✅ | 标准 |
| `image` | ✅ | 标准 |
| `record` | ✅ | 标准 |
| `video` | ✅ | 标准 |
| `file` | ✅ Recv only | 扩展 |
| `rps` | ✅ | 标准 |
| `dice` | ✅ | 标准 |
| `json` | ✅ | 标准 |
| `mface` | ✅ | 扩展 |
| `grey_tips` | ✅ Send only | 扩展 |
| `contact` | ❌ | 标准 |
| `location` | ❌ | 标准 |
| `music` | ❌ | 标准 |
| `shake` | ❌ | 标准 |
| `xml` | ❌ | 标准 |

## 通信方式

| 通信方式 | 支持状态 | 类型 |
|----------|----------|------|
| HTTP | ✅ | 标准 |
| HTTP POST | ✅ | 标准 |
| 正向 WebSocket | ✅ | 标准 |
| 反向 WebSocket | ✅ | 标准 |

连接配置见 [配置](configuration.md#连接类型)。
