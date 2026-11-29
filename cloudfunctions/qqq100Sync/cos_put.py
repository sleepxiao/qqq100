# -*- coding: utf-8 -*-
"""把 JSON 上传到静态托管桶（COS）。

默认走手写的 Signature V5（零依赖），签名结果已与官方 SDK 逐字比对一致；
若环境里恰好装了 qcloud_cos，会自动优先用 SDK。

凭证取自云函数运行时注入的临时密钥（TENCENTCLOUD_SECRETID / SECRETKEY /
SESSIONTOKEN），它们是函数执行角色 TCB_QcsRole 的临时凭据，由平台自动轮换。
代码和环境变量里都不出现任何长期密钥，也不需要用户去控制台申请 API 密钥。
"""
import hashlib
import hmac
import os
import time
import urllib.error
import urllib.parse
import urllib.request

ALGORITHM = "sha1"


def read_credentials():
    """读取运行时临时密钥。缺任何一个都返回 None，调用方据此报错。"""
    secret_id = os.environ.get("TENCENTCLOUD_SECRETID", "").strip()
    secret_key = os.environ.get("TENCENTCLOUD_SECRETKEY", "").strip()
    token = os.environ.get("TENCENTCLOUD_SESSIONTOKEN", "").strip()
    if not (secret_id and secret_key):
        return None
    return {"secret_id": secret_id, "secret_key": secret_key, "token": token or None}


# ------------------------------------------------------------------ 官方 SDK
def _put_with_sdk(bucket, region, key, body, content_type, cache_control, timeout):
    from qcloud_cos import CosConfig, CosS3Client

    creds = read_credentials()
    if not creds:
        raise RuntimeError("运行时未注入临时密钥（TENCENTCLOUD_SECRETID/SECRETKEY）")

    cfg = CosConfig(
        Region=region,
        SecretId=creds["secret_id"],
        SecretKey=creds["secret_key"],
        Token=creds["token"],
        Scheme="https",
        Timeout=timeout,
    )
    client = CosS3Client(cfg)
    kwargs = {"Bucket": bucket, "Body": body, "Key": key, "ContentType": content_type}
    if cache_control:
        kwargs["CacheControl"] = cache_control
    resp = client.put_object(**kwargs)
    return int((resp or {}).get("status_code") or 200)


# ------------------------------------------------------- 手写签名（兜底路径）
def _sha1_hex(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _hmac_sha1_hex(key, text):
    """注意：COS 的 signKey 用的是 HMAC 的十六进制字符串，不是原始字节。
    这一点和多数对象存储实现不同，官方 SDK 里也是 hexdigest() 后再作为 key。"""
    return hmac.new(
        key.encode("utf-8") if isinstance(key, str) else key,
        text.encode("utf-8"),
        hashlib.sha1,
    ).hexdigest()


def _quote(value):
    return urllib.parse.quote(str(value), safe="-_.~")


def _authorization(method, pathname, headers, creds, expires=1800):
    now = int(time.time())
    key_time = "%d;%d" % (now - 60, now + expires)

    keys = sorted(k.lower() for k in headers)
    header_list = ";".join(_quote(k) for k in keys)
    header_string = "&".join("%s=%s" % (_quote(k), _quote(headers[k])) for k in keys)

    http_string = "%s\n%s\n\n%s\n" % (method.lower(), pathname, header_string)
    string_to_sign = "%s\n%s\n%s\n" % (ALGORITHM, key_time, _sha1_hex(http_string))

    sign_key = _hmac_sha1_hex(creds["secret_key"], key_time)
    signature = _hmac_sha1_hex(sign_key, string_to_sign)

    return (
        "q-sign-algorithm=%s&q-ak=%s&q-sign-time=%s&q-key-time=%s"
        "&q-header-list=%s&q-url-param-list=&q-signature=%s"
        % (ALGORITHM, creds["secret_id"], key_time, key_time, header_list, signature)
    )


def _put_manual(bucket, region, key, body, content_type, cache_control, timeout):
    creds = read_credentials()
    if not creds:
        raise RuntimeError("运行时未注入临时密钥（TENCENTCLOUD_SECRETID/SECRETKEY）")

    pathname = "/" + key.lstrip("/")
    host = "%s.cos.%s.myqcloud.com" % (bucket, region)

    sign_headers = {"content-type": content_type, "host": host}
    send_headers = {"Content-Type": content_type}
    if cache_control:
        sign_headers["cache-control"] = cache_control
        send_headers["Cache-Control"] = cache_control
    if creds["token"]:
        sign_headers["x-cos-security-token"] = creds["token"]
        send_headers["x-cos-security-token"] = creds["token"]

    send_headers["Authorization"] = _authorization("put", pathname, sign_headers, creds)

    req = urllib.request.Request(
        "https://%s%s" % (host, pathname), data=body, method="PUT", headers=send_headers
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "ignore")[:600]
        except Exception:  # noqa: BLE001
            pass
        raise RuntimeError("COS PUT %s 失败：HTTP %s %s" % (key, e.code, detail)) from None


# ------------------------------------------------------------------ 对外接口
def put_object(bucket, region, key, body, content_type="application/json",
               cache_control=None, timeout=20):
    """上传一个对象，返回 HTTP 状态码。body 可以是 str 或 bytes。"""
    if isinstance(body, str):
        body = body.encode("utf-8")
    try:
        return _put_with_sdk(bucket, region, key, body, content_type, cache_control, timeout)
    except ImportError:
        return _put_manual(bucket, region, key, body, content_type, cache_control, timeout)


def backend():
    """当前生效的实现，便于自检输出。"""
    try:
        import qcloud_cos  # noqa: F401
        return "qcloud_cos"
    except ImportError:
        return "manual-sigv5"
