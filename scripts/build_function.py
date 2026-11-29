#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 scripts/ 下的抓取与发布逻辑同步进云函数目录。

云函数只能从自己的目录里加载代码，而抓取逻辑只有一份（scripts/sync.py），
所以用一个生成步骤复制过去，避免两处各写一遍然后慢慢漂移。

  python scripts/build_function.py          # 同步
  python scripts/build_function.py --check   # 只检查是否一致，不一致退出码 1
"""
import filecmp
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FUNC_DIR = os.path.join(ROOT, "cloudfunctions", "qqq100Sync")

COPY = [
    ("scripts/sync.py", "sync.py"),
    ("scripts/publish_static.py", "publish_static.py"),
    ("scripts/funds_seed.json", "funds_seed.json"),
]


def main():
    check_only = "--check" in sys.argv
    drift = []
    for src_rel, dst_name in COPY:
        src = os.path.join(ROOT, src_rel)
        dst = os.path.join(FUNC_DIR, dst_name)
        same = os.path.exists(dst) and filecmp.cmp(src, dst, shallow=False)
        if same:
            print("一致  %s" % dst_name)
            continue
        drift.append(dst_name)
        if check_only:
            print("漂移  %s（源 %s 已更新）" % (dst_name, src_rel))
            continue
        os.makedirs(FUNC_DIR, exist_ok=True)
        shutil.copyfile(src, dst)
        print("同步  %s ← %s" % (dst_name, src_rel))

    if check_only and drift:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
