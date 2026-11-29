# -*- coding: utf-8 -*-
"""腾讯云 CloudBase 云函数：抓取纳指100场外基金额度，发布到静态托管。

调用方式：
  定时触发器（7 段 cron，北京时间）每天 11:40 触发，event 为空 → action=run
  手工调试：{"action": "probe"}  只做自检（外网连通性 + 静态托管写权限），不写业务数据

run 做的事：
  1. 复用 scripts/sync.py 的抓取逻辑（同一份代码，CI 与云函数口径一致）
  2. 读回上一次累积的历史（api/_history.json），合并当天数据
  3. 生成 api/latest.json 与 api/history/<code>.json
  4. 用函数执行角色的临时密钥 PUT 到静态托管桶，小程序随即可以读到

没有数据库、没有长期密钥、不依赖本机或 GitHub Actions。
"""
import json
import os
import tempfile
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime

import cos_put
import publish_static
import sync

# 下面三个是公开标识（环境 ID、桶名、访问域名），不含任何密钥
ENV_ID = os.environ.get("QQQ_ENV_ID", "civic-pigeon-d1gc0cqcudc2ccfe0")
BUCKET = os.environ.get(
    "QQQ_STATIC_BUCKET", "fc9c-static-civic-pigeon-d1gc0cqcudc2ccfe0-1532560557"
)
REGION = os.environ.get("QQQ_REGION", "ap-shanghai")
STATIC_BASE = os.environ.get(
    "QQQ_STATIC_BASE", "https://civic-pigeon-d1gc0cqcudc2ccfe0-1532560557.tcloudbaseapp.com"
)

HISTORY_KEY = "api/_history.json"
UA = "Mozilla/5.0 (compatible; qqq100-sync/1.0)"


def _now():
    """云函数容器默认是 UTC，交易日必须按东八区算，否则夜里跑会错一天。"""
    return datetime.now(sync.CST)


def _get_json(url, timeout=20):
    """读取公网 JSON，404 返回 None，其它错误抛出。"""
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def _put_json(key, payload, cache_control="max-age=300"):
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    status = cos_put.put_object(
        BUCKET, REGION, key, body, content_type="application/json",
        cache_control=cache_control,
    )
    return status, len(body.encode("utf-8"))


def load_history():
    """读回累积历史。读取失败时返回 None，让调用方决定是否中止，
    避免一次网络抖动把十几天的历史覆盖成单日。"""
    try:
        payload = _get_json("%s/%s?t=%d" % (STATIC_BASE, HISTORY_KEY, int(time.time())))
    except Exception as e:  # noqa: BLE001
        return None, "读取历史失败：%s" % e
    if not payload or "dates" not in payload:
        return {"dates": {}}, None
    return payload, None


def carry_index():
    """行情抓取失败时沿用上一份已发布的指数数据。

    指数快照自带 data_date，界面上显示的是那一天的数据，因此沿用不会误导；
    比清空或写 null 更有用（涨跌幅区块不会突然空掉）。
    """
    try:
        prev = _get_json("%s/api/latest.json?t=%d" % (STATIC_BASE, int(time.time())))
    except Exception:  # noqa: BLE001
        return None
    return (prev or {}).get("index")


def probe():
    """自检：临时密钥、外网抓取、静态托管写权限、公网回读。"""
    out = {"action": "probe", "ok": False}

    creds = cos_put.read_credentials()
    out["credentials"] = {
        "present": bool(creds),
        "has_token": bool(creds and creds["token"]),
        "secret_id_tail": (creds["secret_id"][-4:] if creds else None),
    }
    out["upload_backend"] = cos_put.backend()

    # 1. 外网抓取：拿一只确定在清单里的基金
    try:
        raw = sync.http_get(
            "https://fundmobapi.eastmoney.com/FundMApi/FundRateInfo.ashx"
            "?FCODE=000834&deviceid=1&plat=Android&product=EFund&version=6.2.8",
            timeout=15,
        )
        out["fetch"] = {"ok": bool(raw) and "Data" in raw, "bytes": len(raw)}
    except Exception as e:  # noqa: BLE001
        out["fetch"] = {"ok": False, "error": str(e)}

    # 2. 行情接口：分成两个端点单独报告，便于判断是哪个断了
    endpoints = {
        "kline": "https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=%s"
                 "&klt=101&fqt=1&lmt=6&end=20500101&fields1=f1,f2,f3,f4"
                 "&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61" % sync.INDEX_SECID,
        "quote": "https://push2.eastmoney.com/api/qt/stock/get?secid=%s"
                 "&fields=f43,f58,f59,f60,f86,f170&ut=fa5fd1943c7b386f172d6893dbfba10b"
                 % sync.INDEX_SECID,
    }
    out["index_api"] = {}
    for name, url in endpoints.items():
        try:
            raw = sync.http_get(url, timeout=12, referer="https://quote.eastmoney.com/")
            out["index_api"][name] = {"ok": '"data"' in raw, "bytes": len(raw)}
        except Exception as e:  # noqa: BLE001
            out["index_api"][name] = {"ok": False, "error": str(e)[:120]}

    # 3. 写权限
    key = "api/_probe.json"
    stamp = _now().strftime("%Y-%m-%d %H:%M:%S")
    try:
        status, size = _put_json(key, {"probe_at": stamp, "env": ENV_ID},
                                 cache_control="no-cache")
        out["upload"] = {"ok": status == 200, "status": status, "bytes": size}
    except Exception as e:  # noqa: BLE001
        out["upload"] = {"ok": False, "error": "%s: %s" % (type(e).__name__, e)}
        return out

    # 3. 公网回读（走 CDN，可能比写入稍慢，失败不判定整体失败）
    try:
        back = _get_json("%s/%s?t=%d" % (STATIC_BASE, key, int(time.time())), timeout=15)
        out["readback"] = {"ok": bool(back), "probe_at": (back or {}).get("probe_at")}
    except Exception as e:  # noqa: BLE001
        out["readback"] = {"ok": False, "error": str(e)}

    out["ok"] = bool(out["credentials"]["present"] and out["fetch"]["ok"] and out["upload"]["ok"])
    return out


def run():
    started = time.time()

    rows = sync.build(use_discover=False)
    if not rows:
        return {"ok": False, "error": "抓取结果为空，不发布（避免把线上数据覆盖成空）"}

    index = sync.fetch_index()
    index_carried = False
    if not index:
        index = carry_index()
        index_carried = bool(index)

    history, err = load_history()
    if history is None:
        return {"ok": False, "error": err + "；已中止，线上数据保持不变"}

    now_dt = _now()
    now = now_dt.isoformat(timespec="seconds")
    trade_date = now_dt.date().isoformat()
    payload = {
        "trade_date": trade_date,
        "generated_at": now,
        "total": len(rows),
        "index": index,
        "rows": rows,
    }

    normalized = [publish_static.normalize(r, trade_date, now) for r in rows]
    history = publish_static.merge_history(history, trade_date, normalized)

    tmp = tempfile.mkdtemp(prefix="qqq100-")
    stat = publish_static.build(payload, tmp, history)

    # 累积历史单独一份，供下次运行时读回
    history_body = json.dumps(history, ensure_ascii=False, separators=(",", ":"))
    api_dir = os.path.join(tmp, "api")
    keys = []
    for dirpath, _dirnames, filenames in os.walk(api_dir):
        for name in filenames:
            abs_path = os.path.join(dirpath, name)
            rel = os.path.relpath(abs_path, api_dir).replace(os.sep, "/")
            keys.append(("api/" + rel, abs_path))

    uploaded = 0
    failed = []
    for key, abs_path in keys:
        with open(abs_path, "r", encoding="utf-8") as f:
            body = f.read()
        cache = "max-age=300"
        try:
            cos_put.put_object(BUCKET, REGION, key, body,
                               content_type="application/json", cache_control=cache)
            uploaded += 1
        except Exception as e:  # noqa: BLE001
            failed.append("%s: %s" % (key, e))

    # 历史最后写：上面任何一步失败都不会污染下次运行的输入
    try:
        cos_put.put_object(BUCKET, REGION, HISTORY_KEY, history_body,
                           content_type="application/json", cache_control="no-cache")
        uploaded += 1
    except Exception as e:  # noqa: BLE001
        failed.append("%s: %s" % (HISTORY_KEY, e))

    tt_open = sum(1 for r in rows if r.get("tt_status") in ("open", "limited"))
    ali_open = sum(1 for r in rows if r.get("ali_status") == "open")
    return {
        "ok": not failed,
        "action": "run",
        "trade_date": trade_date,
        "generated_at": now,
        "rows": len(rows),
        "tt_buyable": tt_open,
        "ali_buyable": ali_open,
        "quota_max": max((r.get("quota") or 0) for r in rows),
        "index": index,
        "index_carried": index_carried,
        "history_days": len(history.get("dates", {})),
        "uploaded": uploaded,
        "failed": failed[:5],
        "latest_bytes": stat["latest_bytes"],
        "elapsed_s": round(time.time() - started, 1),
    }


def main_handler(event, context=None):
    action = "run"
    if isinstance(event, dict) and event.get("action"):
        action = event["action"]
    try:
        if action == "probe":
            return probe()
        if action == "index":
            item = sync.fetch_index()
            return {"action": "index", "ok": bool(item), "index": item}
        return run()
    except Exception as e:  # noqa: BLE001
        return {
            "ok": False,
            "action": action,
            "error": "%s: %s" % (type(e).__name__, e),
            "trace": traceback.format_exc()[-1500:],
        }


if __name__ == "__main__":
    print(json.dumps(main_handler({"action": "probe"}), ensure_ascii=False, indent=2))


# CloudBase 创建函数时默认入口是 index.main，SCF 习惯是 index.main_handler，
# 两个名字都指向同一份实现，避免入口名不一致导致 handler not found。
main = main_handler
