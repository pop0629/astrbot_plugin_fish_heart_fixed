#!/usr/bin/env python3
"""鱼的心 作息覆盖诊断 —— 只读，不改任何东西。

用法：
    python3 sleep_diag.py

在 /AstrBot/data/plugin_data/astrbot_plugin_fish_heart_fixed/ 下有 state.json。
"""

import json
import os
import sys
from datetime import datetime

# ---------- 找 state.json ----------
cands = [
    "/AstrBot/data/plugin_data/astrbot_plugin_fish_heart_fixed/state.json",
    "/AstrBot/data/plugin_data/astrbot_plugin_fish_heart/state.json",
]
p = None
for c in cands:
    if os.path.exists(c):
        p = c
        break
if not p:
    # 兜底搜
    for root in ("/AstrBot/data/plugin_data",):
        for d in os.listdir(root) if os.path.isdir(root) else []:
            if "fish_heart" in d:
                f = os.path.join(root, d, "state.json")
                if os.path.exists(f):
                    p = f
                    break
        if p:
            break

if not p:
    print("❌ 没找到 state.json，手动指定路径：python3 sleep_diag.py <path>")
    sys.exit(1)

print(f"state.json: {p}")
print(f"修改时间: {datetime.fromtimestamp(os.path.getmtime(p)):%Y-%m-%d %H:%M:%S}")
print(f"现在时间: {datetime.now():%Y-%m-%d %H:%M:%S}")
print()

with open(p, encoding="utf-8") as f:
    st = json.load(f)

# ---------- 1. 覆盖字段 ----------
print("=== 1. state 里的 sleep_override ===")
ov = st.get("sleep_override")
print(f"  原始值: {json.dumps(ov, ensure_ascii=False)}")
if not ov:
    print("  ⚠️  空 —— 面板写入根本没落到 state 文件")
else:
    print(f"  day      = {ov.get('day')!r}")
    print(f"  base_wake= {ov.get('base_wake')!r}")
    print(f"  bedtime  = {ov.get('bedtime')!r}")
    print(f"  wake     = {ov.get('wake')!r}")

# ---------- 2. 配置里的默认作息 ----------
print("\n=== 2. 配置文件的 sleep ===")
cfg_path = None
for c in ("/AstrBot/data/config/astrbot_plugin_fish_heart_fixed_config.json",
          "/AstrBot/data/config/astrbot_plugin_fish_heart_config.json"):
    if os.path.exists(c):
        cfg_path = c
        break
if cfg_path:
    print(f"  配置: {cfg_path}")
    with open(cfg_path, encoding="utf-8-sig") as f:
        cfg = json.load(f)
    sl = cfg.get("sleep", {})
    print(f"  enabled  = {sl.get('enabled')!r}")
    print(f"  bedtime  = {sl.get('bedtime')!r}")
    print(f"  wake     = {sl.get('wake')!r}")
else:
    print("  ⚠️  没找到配置文件")

# ---------- 3. 判定归天 ----------
print("\n=== 3. 归天判定 ===")


def base_logical_day(dt, wake_str):
    hh, mm = int(wake_str.split(":")[0]), int(wake_str.split(":")[1])
    cur = dt.hour * 60 + dt.minute
    w = hh * 60 + mm
    if cur < w:
        from datetime import timedelta
        return (dt - timedelta(days=1)).strftime("%Y-%m-%d")
    return dt.strftime("%Y-%m-%d")


now = datetime.now()
bw = (ov or {}).get("base_wake")
if bw:
    cur_day = base_logical_day(now, str(bw))
    print(f"  用 base_wake={bw} 算当前作息日: {cur_day}")
else:
    print("  没有 base_wake（旧数据），用配置 wake 算")
    wk = "07:30"
    try:
        with open(cfg_path, encoding="utf-8-sig") as f:
            wk = json.load(f).get("sleep", {}).get("wake", "07:30")
    except Exception:
        pass
    cur_day = base_logical_day(now, str(wk))
    print(f"  用配置 wake={wk} 算当前作息日: {cur_day}")

if ov and str(ov.get("day")) == cur_day:
    print(f"  ✅ 匹配 —— 覆盖应当生效")
elif ov:
    print(f"  ❌ 不匹配！override.day={ov.get('day')} vs 当前={cur_day}")
    print("     这就是「面板改了但不生效」的直接原因")

print("\n" + "=" * 50)
print("把以上完整输出发回。")
