#!/usr/bin/env python3
"""发包前检查：版本号与 CHANGELOG 是否对齐。

用法：
    python3 check_release.py          # 检查
    python3 check_release.py --fix    # 缺失时提示该写什么

检查项：
1. main.py 的 VERSION 与 metadata.yaml 的 version 一致
2. CHANGELOG.md 里有对应版本的「## x.y.z」小节
3. CHANGELOG.md 版本速览表里有对应版本行
4. 速览表行数与正文小节数一致
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ok = True


def fail(msg):
    global ok
    ok = False
    print(f"❌ {msg}")


def main():
    main_py = (ROOT / "main.py").read_text(encoding="utf-8")
    meta = (ROOT / "metadata.yaml").read_text(encoding="utf-8")
    log = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")

    m1 = re.search(r'^VERSION\s*=\s*"([^"]+)"', main_py, re.M)
    m2 = re.search(r"^version:\s*(\S+)", meta, re.M)
    if not m1:
        fail("main.py 里没找到 VERSION")
        return
    if not m2:
        fail("metadata.yaml 里没找到 version")
        return

    v_main, v_meta = m1.group(1), m2.group(1)
    print(f"main.py VERSION = {v_main}")
    print(f"metadata version = {v_meta}")
    if v_main != v_meta:
        fail(f"版本号不一致：main.py={v_main} metadata={v_meta}")
    else:
        print("✅ 两处版本号一致")

    # CHANGELOG 正文小节
    sections = re.findall(r"^## (\d+\.\d+\.\d+)\s*$", log, re.M)
    if v_main not in sections:
        fail(f"CHANGELOG.md 缺少「## {v_main}」小节")
        print(f"   请在「## 版本速览」下方补写：\n\n## {v_main}\n\n简介：\n\n### 修复\n- \n\n---\n")
    else:
        print(f"✅ CHANGELOG 有 ## {v_main} 小节")

    # 速览表
    quick = re.findall(r"^\|\s*(\d+\.\d+\.\d+)\s*\|", log, re.M)
    if v_main not in quick:
        fail(f"CHANGELOG 版本速览表缺少 {v_main} 行")
        print(f'   请在速览表首行补：| {v_main} | 一句话简介 |')
    else:
        print(f"✅ 速览表有 {v_main} 行")

    missing = [s for s in sections if s not in quick]
    if missing:
        fail(f"这些版本有正文小节但速览表没列：{missing}")
    extra = [q for q in quick if q not in sections]
    if extra:
        fail(f"这些版本速览表有但正文没小节：{extra}")

    print()
    if ok:
        print("✅ 发版检查通过")
        return 0
    print("❌ 发版检查未通过，补齐后再提交")
    return 1


if __name__ == "__main__":
    sys.exit(main())
