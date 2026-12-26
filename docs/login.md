# 登录与签名

相关字段都在 `appconfig.json` 的 `login` 下，完整示例见 [配置](configuration.md)。

## 协议类型

`login.protocol` 决定用哪套客户端参数登录，目前内置这几套：

| 取值 | 说明 |
|------|------|
| `linux` | 默认，PC 端 Linux QQ |
| `windows` | PC 端 Windows QQ |
| `macos` | PC 端 macOS QQ |
| `android_phone` | 安卓手机 QQ 9.1.60 |
| `android_pad` | 安卓平板 QQ 9.3.70 |

前三个用的是 PC 参数，后两个是安卓实现，参数和封包细节参照 Lagrange V2：

- 每个 SSO 包的保留头都会带上 `MsgType = 32` 和 `NtCoreVersion = 100`；
- 拉用户资料时，用 uin 查的 `0xFE1_2` 单独放行，`MsgType` 置 0；用 uid 查的 `0xFE1_8` 仍然是 32；
- 文件相关的 OIDB（`0xE37_1700`、`0x6D9_4`）把保留字段填 1。

切协议不用改代码，改配置就行。不过安卓协议必须搭配支持安卓接口的签名服务，而且风控表现和 PC 端不一定一样，建议先拿小号试。

登录密码写在 `login.password`，配置了密码就走密码登录，留空则走扫码登录；`login.protocol` 为 `android_phone` 或 `android_pad` 时必须填写，否则启动时直接报错。

## 签名服务

登录 QQ 时需要签名服务为关键数据包签名。除示例所用的 [Lagrange 提供的签名服务 `https://sign.lagrangecore.org`](https://github.com/LagrangeDev/SignApiGuide)，本项目也提供[自建的签名 API](https://api.harcic.me/api/sign/manage)，目前的长时间测试没有遇到风控/踢出问题，注册应该是更加简单的。其步骤大致如下：

1. 登录您的 GitHub 账户；
2. 设置 Owner QQ；
3. 创建 access key 并绑定您的 Bot QQ。

```json
{
  "login": {
    "uin": 1234567890,
    "signer_url": "https://api.harcic.me",
    "signer_token": "YOUR_ACCESS_TOKEN"
  }
}
```

若需要接入其它签名服务，把 `signer_url` 与 `signer_token` 换成对应服务提供的信息即可。

### PC 协议

PC 端签名请求会发到 `{signer_url}/api/sign/sec-sign`。

### 安卓协议

选了 `android_phone` 或 `android_pad` 之后，登录走的是 OICQ `0x810_9` 那套包，和 PC 的 NT 登录不是一条路。安卓签名走的是另一套约定：三个接口都以 `{signer_url}` 为基础地址平级排列，请求体包含 `uin`、`cmd`、`seq`、`buffer`、`guid`、`version`、`qua`，返回里从 `data.sign`、`data.token`、`data.extra` 读签名。

- `{signer_url}/sign`：拿签名
- `{signer_url}/energy`：拿 TLV 544
- `{signer_url}/get_tlv553`：拿 TLV 553

签名服务必须同时支持这三个接口，缺一个都可能登录失败；只支持 PC 那套规范的服务切到安卓协议会直接卡在签名失败。`signer_token` 会作为 Bearer Token 随请求发送。某个接口在上述地址返回 404 时，会改用 hiro-qq 原来的布局 `{signer_url}/api/sign`（`energy`、`get_tlv553` 接在它后面），所以按旧布局部署的服务也还能用。

## 从签名服务器获取 appinfo

`login.fetch_appinfo` 默认关闭。打开后，启动时会先向签名服务拉取一份 appinfo，拉到了就直接用，拉不到会自动退回内置参数，不会因此登不上。如果签名服务没提供这个接口，保持关闭就行。

```json
{
  "login": {
    "fetch_appinfo": true
  }
}
```

开启后，`login.protocol` 只负责两件事：决定签名接口走 PC 还是安卓，以及拉取失败时用哪套内置参数兜底。

请求地址是在签名接口后面接 `/appinfo_v2`：

- PC 协议：`{signer_url}/api/sign/sec-sign/appinfo_v2`
- 安卓协议：`{signer_url}/sign/appinfo_v2`

返回格式兼容 Lagrange V2，读取 `data` 或 `value` 对象。

<details>
<summary>读取的字段列表</summary>

- 基本字段：`os`、`kernel`、`vendor_os`、`qua`、`current_version`、`pt_version`、`sso_version`、`package_name`、`app_id`、`sub_app_id`、`app_client_version`
- `sdk_info`：`sdk_version`、`misc_bit_map`、`sub_sig_map`、`main_sig_map`

</details>

## 自定义 appinfo.json

`appinfo.json` 是可选文件。不用自定义协议时，不需要创建它，保持 `login.use_custom` 为 `false`，程序会用 `login.protocol` 指定的内置参数。

如需使用自定义协议，请将下面的示例保存为本地 `appinfo.json`（或替换为目标客户端对应的参数），再在 `appconfig.json` 的 `login` 中启用自定义协议并填写该文件路径：

注意，自定义协议版本可能与前文提到的签名服务不兼容。遇到这种情况时，需要自行准备兼容的签名服务，并在 `login.signer_url` 和 `login.signer_token` 中填写对应配置。

```json
{
  "login": {
    "use_custom": true,
    "appinfo_path": "./appinfo.json"
  }
}
```

`appinfo.json` 需要包含 Lagrange `AppInfo` 使用的字段。下面以项目内置的 Linux 协议参数展示完整格式；若要模拟其他客户端，请替换为与目标客户端版本匹配的参数：

```json
{
  "Os": "Linux",
  "Kernel": "Linux",
  "VendorOs": "linux",
  "CurrentVersion": "3.2.26-46494",
  "MiscBitmap": 32764,
  "PtVersion": "2.0.0",
  "SsoVersion": 19,
  "PackageName": "com.tencent.qq",
  "WtLoginSdk": "nt.wtlogin.0.0.1",
  "AppId": 1600001615,
  "SubAppId": 537345891,
  "AppIdQrCode": 13697054,
  "AppClientVersion": 46494,
  "MainSigMap": 169742560,
  "SubSigMap": 0,
  "NtLoginType": 1,
  "Qua": "V1_LNX_NQ_3.2.26_46494_GW_B"
}
```

## 自定义 sign provider

除了把 `signer_url` 指向一个 HTTP 签名服务，也可以直接在本进程内签名：把实现写进 `sign_provider.py`，再在配置里打开开关。该文件在 `.gitignore` 中、不随仓库提交，可以放心写入自己的算法。

```json
{
  "login": {
    "use_custom_sign_provider": true,
    "sign_provider_path": "./sign_provider.py",
    "sign_provider_entry": "sign_provider"
  }
}
```

入口方法是一个工厂，参数由 hiro-qq 在每次连接时传入，返回值是一个异步签名函数：

```python
def sign_provider(sign_url, uin, guid, qua):
    async def get_sign(cmd, seq, buf):
        # ...
        return {"sign": "<hex>", "token": "<hex>", "extra": "<hex>"}

    return get_sign
```

几个要点：

- `sign_url` 就是 `login.signer_url` 拼上 token 后的地址，用不用由你决定；`uin`、`guid`、`qua` 是当次连接的真实值。
- hiro-qq 每次 `run()` 都会重新调用工厂，所以启动阶段拿不到设备信息也不影响；文件本身只加载一次。
- 返回值需要 `sign` / `token` / `extra` 三个十六进制串，返回空 dict 表示这个包不签名。
- 算法里如果用到 nonce，它是与 `time(NULL)` 绑定的：必须自己取当前 Unix 秒，不能缓存。
- `sign_provider_entry` 填文件中定义的方法名，可以同时放多个实现按需切换。
- 这个工厂拿不到协议名，只有 `qua`。要在里面区分 PC 和安卓，按 `qua` 是不是 `V1_AND_` 开头判断就行。
