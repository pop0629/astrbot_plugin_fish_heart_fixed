#!/usr/bin/env python3
"""鱼的心 作息覆盖诊断 v2 —— 直接打接口，看真实返回。

用法（在 AstrBot 根目录）：
    python3 sleep_diag2.py

只发 GET 到面板接口读取状态，不写入任何东西。
"""

import json
import os
import sys
import urllib.request

HOST = "http://127.0.0.1"
# 端口从配置文件读
PORTS = [6185, 6186, 6196, 6187]


def find_port():
    cands = [
        "/AstrBot/data/cmd_config.json",
        "/AstrBot/data/config/cmd_config.json",
    ]
    for c in cands:
        if not os.path.exists(c):
            continue
        try:
            with open(c, encoding="utf-8-sig") as f:
                d = json.load(f)
            p = d.get("dashboard", {}).get("port") or d.get("dashboard_port")
            if p:
                return int(p)
        except Exception:
            pass
    return None


port = find_port()
if not port:
    print("没自动找到面板端口，试试常见端口…")
    for p in PORTS:
        try:
            urllib.request.urlopen(f"{HOST}:{p}/", timeout=2)
            port = p
            break
        except Exception:
            continue

if not port:
    print("❌ 找不到面板端口。手动改脚本里的 PORTS。")
    sys.exit(1)

print(f"面板端口: {port}")

base = f"{HOST}:{port}/astrbot_plugin_fish_heart_fixed"
urls = [
    f"{base}/state",
    f"{HOST}:{port}/api/plugin/page/astrbot_plugin_fish_heart_fixed/state",
]

print("\n=== 尝试读取 state ===")
got = None
for u in urls:
    try:
        with urllib.request.urlopen(u, timeout=5) as r:
            body = r.read().decode("utf-8", "replace")
        print(f"✅ {u}")
        try:
            got = json.loads(body)
            break
        except Exception:
            print(f"   返回不是 JSON，前 200 字：{body[:200]}")
    except Exception as e:
        print(f"✗ {u}  -> {type(e).__name__}: {e}")

if not got:
    print("\n面板接口需要登录态，匿名读不到。改用第 1 个脚本 sleep_diag.py。")
    sys.exit(0)

data = got.get("data", got)
sl = data.get("sleep", {})
print("\n=== sleep 字段 ===")
for k in ("enabled", "override", "base_bedtime", "base_wake", "bedtime", "wake", "asleep"):
    print(f"  {k:14s} = {sl.get(k)!r}")

ov = sl.get("override") or {}
cur_day = data.get("sleep_override_day")
print(f"\nsleep_override_day = {cur_day!r}")
if ov:
    print(f"override.day       = {ov.get('day')!r}")
    print(f"override.base_wake = {ov.get('base_wake')!r}")
    print("\n✅ 覆盖存在")
else:
    print("\n❌ override 为空 —— 写入没生效或被清掉了")
