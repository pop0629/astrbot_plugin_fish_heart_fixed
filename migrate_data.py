#!/usr/bin/env python3
"""把原版 fish_heart 的数据迁移到 fixed 版。

原版目录: data/plugin_data/astrbot_plugin_fish_heart/
新版目录: data/plugin_data/astrbot_plugin_fish_heart_fixed/

用法:
    python3 migrate_data.py                 # 自动探测 AstrBot 的 data 目录
    python3 migrate_data.py --data-root /path/to/AstrBot/data
    python3 migrate_data.py --dry-run       # 只看会做什么，不写盘

安全策略:
    - 默认不覆盖新版已有数据（除非 --force）
    - 迁移前自动备份原文件
    - state.json 会做一次校验，能解析才写入
"""

import argparse
import json
import os
import shutil
import sys
import time

OLD_NAME = "astrbot_plugin_fish_heart"
NEW_NAME = "astrbot_plugin_fish_heart_fixed"


def find_data_root(explicit: str | None) -> str | None:
    """定位 AstrBot 的 data 目录。"""
    if explicit:
        return explicit if os.path.isdir(explicit) else None

    candidates = [
        os.path.expanduser("~/AstrBot/data"),
        os.path.expanduser("~/astrbot/data"),
        "/AstrBot/data",
        "/opt/AstrBot/data",
        "/opt/astrbot/data",
        os.path.join(os.getcwd(), "data"),
    ]
    for c in candidates:
        if os.path.isdir(os.path.join(c, "plugin_data")):
            return c
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", help="AstrBot 的 data 目录")
    ap.add_argument("--dry-run", action="store_true", help="只演练，不写盘")
    ap.add_argument("--force", action="store_true", help="覆盖新版已有数据")
    args = ap.parse_args()

    data_root = find_data_root(args.data_root)
    if not data_root:
        print("❌ 找不到 AstrBot 的 data/plugin_data 目录。")
        print("   请用 --data-root 指定，例如：")
        print("   python3 migrate_data.py --data-root ~/AstrBot/data")
        return 2

    plugin_data = os.path.join(data_root, "plugin_data")
    src = os.path.join(plugin_data, OLD_NAME)
    dst = os.path.join(plugin_data, NEW_NAME)

    print(f"数据根目录: {data_root}")
    print(f"  源目录 (原版): {src}")
    print(f"  目标目录(新版): {dst}")
    print()

    if not os.path.isdir(src):
        print(f"❌ 源目录不存在: {src}")
        print("   原版插件是否曾经运行过？数据目录只在首次启动后创建。")
        return 2

    files = sorted(os.listdir(src))
    if not files:
        print("⚠️  源目录是空的，没有可迁移的数据。")
        return 1

    print("源目录内容:")
    for f in files:
        fp = os.path.join(src, f)
        size = os.path.getsize(fp) if os.path.isfile(fp) else 0
        kind = "目录" if os.path.isdir(fp) else f"{size} 字节"
        print(f"  - {f:32s} {kind}")
    print()

    # 校验 state.json
    state_src = os.path.join(src, "state.json")
    if os.path.isfile(state_src):
        try:
            with open(state_src, encoding="utf-8") as fh:
                st = json.load(fh)
            print(f"✅ state.json 可解析（{len(st)} 个顶层键）")
            for k in ("umo", "desire", "desire_awakened", "adult_paused"):
                if k in st:
                    v = st[k]
                    if isinstance(v, (int, float, bool, str)):
                        print(f"     {k} = {v!r}")
        except Exception as e:
            print(f"❌ state.json 解析失败，拒绝迁移: {e}")
            return 1
    else:
        print("⚠️  源目录里没有 state.json（可能只迁移配置）")

    os.makedirs(dst, exist_ok=True)

    # ---- 配置迁移（AstrBot 的配置文件按插件名存放）----
    cfg_dir = os.path.join(data_root, "config")
    cfg_src = os.path.join(cfg_dir, f"{OLD_NAME}_config.json")
    cfg_dst = os.path.join(cfg_dir, f"{NEW_NAME}_config.json")
    migrate_cfg = False
    if os.path.isfile(cfg_src):
        if os.path.exists(cfg_dst) and not args.force:
            print(f"⏭  跳过配置 {os.path.basename(cfg_dst)}（已存在，用 --force 覆盖）")
        else:
            migrate_cfg = True
            print(f"配置: {os.path.basename(cfg_src)} -> {os.path.basename(cfg_dst)}")
    else:
        print(f"ℹ️  没有找到原版配置 {cfg_src}（跳过配置迁移）")

    planned = []
    for f in files:
        s = os.path.join(src, f)
        d = os.path.join(dst, f)
        if os.path.exists(d) and not args.force:
            print(f"⏭  跳过 {f}（新版已存在，用 --force 覆盖）")
            continue
        planned.append((f, s, d))

    if not planned:
        print("\n没有需要迁移的文件。")
        return 0

    print(f"\n准备迁移 {len(planned)} 项:")
    for f, s, d in planned:
        print(f"  {f} -> {d}")

    if args.dry_run:
        print("\n(--dry-run，未写入任何文件)")
        return 0

    # 备份新版已有文件
    stamp = time.strftime("%Y%m%d-%H%M%S")
    for f, s, d in planned:
        if os.path.exists(d):
            bak = f"{d}.bak-{stamp}"
            shutil.move(d, bak)
            print(f"  已备份旧文件 -> {os.path.basename(bak)}")

    for f, s, d in planned:
        if os.path.isdir(s):
            if os.path.isdir(d):
                shutil.rmtree(d)
            shutil.copytree(s, d)
        else:
            shutil.copy2(s, d)
        print(f"  ✅ {f}")

    if migrate_cfg:
        if os.path.exists(cfg_dst):
            bak = f"{cfg_dst}.bak-{stamp}"
            shutil.move(cfg_dst, bak)
            print(f"  已备份旧配置 -> {os.path.basename(bak)}")
        shutil.copy2(cfg_src, cfg_dst)
        print(f"  ✅ {os.path.basename(cfg_dst)}")
    elif not os.path.isfile(cfg_src):
        pass
    else:
        pass

    print("\n迁移完成。")
    print("提示：如果新版插件正在运行，请重启 AstrBot 让它重新读取 state.json。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
