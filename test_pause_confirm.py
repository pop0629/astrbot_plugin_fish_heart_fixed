#!/usr/bin/env python3
"""fish_heart_fixed 的判定逻辑测试（不加载整个插件）。

只抽取改动涉及的两个正则与新方法语义做验证：
  1) 关怀句式不能算喊停
  2) 明确喊停仍然立即生效
  3) 模糊喊停进入待确认
  4) 待确认的三种收敛结果
"""
import re
import sys

SRC = "/var/minis/workspace/fh_fixed/main.py"
src = open(SRC, encoding="utf-8").read()

def grab(name):
    """从源码里抽出 `NAME = re.compile(...)` 定义。"""
    start = src.index(name + " = re.compile(")
    tail = src[start:]
    depth = 0
    for i, ch in enumerate(tail):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0:
                return tail[: i + 1]
    raise AssertionError(name)

ns = {"re": re}
for n in ("ADULT_CARE_RE", "ADULT_CARE_SOFT_RE"):
    exec(grab(n), ns)

ok = total = 0
def check(name, cond, extra=""):
    global ok, total
    total += 1
    ok += bool(cond)
    print(f"{'PASS' if cond else 'FAIL'}  {name} {extra}")

def is_care(t):
    return bool(ns["ADULT_CARE_RE"].search(t) or ns["ADULT_CARE_SOFT_RE"].search(t))

# ---- 关怀句式（不应算喊停）----
CARE = [
    "我扶着呢你按照自己的节奏来不舒服就停下哦",   # 真实日志原话
    "你不舒服就说",
    "要是疼就告诉我",
    "如果觉得难受就停",
    "你要是受不了就喊我停",
    "万一痛了就说一声",
]
for t in CARE:
    check(f"关怀识别 [{t[:14]}]", is_care(t))

# ---- 真喊停（不能被当成关怀）----
STOP = [
    "不要了", "停下", "算了", "不要", "停", "别",
    "我不想继续了", "快停", "不舒服", "有点难受",
]
for t in STOP:
    check(f"喊停不误判为关怀 [{t[:10]}]", not is_care(t))

# ---- 明确 vs 模糊（模拟 _is_unambiguous_stop 的正则）----
PATS = (
    r"(?:^|[，,。！？!?；;\s])(?:不要了|不想了|算了|不来了|不做了)(?:$|[，,。！？!?；;\s])",
    r"(?:^|[，,。！？!?；;\s])(?:快停|赶紧停|马上停|立刻停)(?:$|[，,。！？!?；;\s])",
    r"^(?:不要|不行|不可以|停|别)$",
)
def unambiguous(t):
    return any(re.search(p, t.strip()) for p in PATS)

for t in ["不要了", "算了", "快停", "停", "不要"]:
    check(f"明确喊停 [{t}]", unambiguous(t))
for t in ["停下来哦", "不舒服就停下", "等等", "累了", "先停一下"]:
    check(f"模糊不算明确 [{t}]", not unambiguous(t))

# ---- 待确认收敛逻辑（纯状态机复现）----
class Pending:
    def __init__(self, turns=1):
        self.left = turns
    def active(self):
        return self.left > 0
    def tick(self, text):
        if not self.active():
            return "idle"
        self.left = max(0, self.left - 1)
        if text:
            if any(k in text for k in ("继续", "不是", "别停", "不要停", "没让你停")):
                self.left = 0
                return "resume"
            if unambiguous(text):
                self.left = 0
                return "pause"
        if not self.active():
            self.left = 0
            return "timeout"
        return "waiting"

p = Pending(1)
check("确认：说继续 -> 恢复", p.tick("继续吧") == "resume")

p = Pending(1)
check("确认：再说停 -> 暂停", p.tick("不要了") == "pause")

p = Pending(1)
check("确认：无回应 -> 超时暂停", p.tick("今天天气不错") == "timeout")

p = Pending(2)
check("确认：多轮等待", p.tick("嗯") == "waiting")
check("确认：第二轮超时", p.tick("嗯") == "timeout")

p = Pending(2)
check("确认：中途否定继续", p.tick("不是 我没事") == "resume")

# 自然语言叫停总开关（nl_stop_enabled）
check("开关：方法存在", "_nl_stop_enabled" in src)
check("开关：默认关闭", 'self._cfg("desire.nl_stop_enabled", False)' in src)
check("开关：判定前生效", "if not self._nl_stop_enabled()" in src)
check("开关：身体不适不受限", 
      "if not self._nl_stop_enabled() and not has_discomfort:" in src)
check("开关：schema 已定义", 
      '"nl_stop_enabled"' in open("/var/minis/workspace/fh_fixed/_conf_schema.json", encoding="utf-8-sig").read())

# 成人场景延后入睡（只推入睡，起床不变）
check("延后：方法存在", "_adult_bedtime_floor_ts" in src)
check("延后：默认关闭",
      'self._cfg("desire.adult_postpone_sleep", False)' in src)
check("延后：默认 10 分钟",
      'self._cfg("desire.adult_postpone_minutes", 10)' in src)
check("延后：记录场景结束", 'st["adult_scene_ended_ts"] = time.time()' in src)
check("延后：只推 bed_dt", "bed_dt = cand" in src)
check("延后：wake_dt 不动", "wake_dt = wake_dt + timedelta(minutes=bed_delay)" not in src)
_sch = open("/var/minis/workspace/fh_fixed/_conf_schema.json", encoding="utf-8-sig").read()
check("延后：schema 两项",
      '"adult_postpone_sleep"' in _sch and '"adult_postpone_minutes"' in _sch)

# 时长校验：只推入睡 -> 睡眠变短
from datetime import datetime, timedelta
def window(b0, w, floor_min=None):
    sl = (w - b0) % 1440
    wake = datetime(2026, 1, 1) + timedelta(days=1, minutes=w)
    bed = wake - timedelta(minutes=sl)
    if floor_min is not None:
        f = datetime(2026, 1, 1) + timedelta(days=1, minutes=floor_min)
        if bed.timestamp() < f.timestamp():
            bed = f
    return bed, wake

b, wk = window(23*60+30, 7*60+30)
# 场景在 23:45 结束，+10 分钟 -> 23:55 才睡
b2, wk2 = window(23*60+30, 7*60+30, floor_min=23*60+55)
check("延后：入睡推到 23:55", b2.hour == 23 and b2.minute == 55, b2)
check("延后：起床不变", wk2 == wk, (wk2, wk))
check("延后：睡眠变短", (wk2-b2) < (wk-b), (wk2-b2, wk-b))

# 下限早于原入睡点：真实代码是 `if bed_ts < floor_ts` 才覆盖，
# 即床点已晚于下限时不推。这里直接复刻该判断验证。
def apply_floor(bed, wake, floor_dt):
    if floor_dt is not None and bed.timestamp() < floor_dt.timestamp():
        bed = floor_dt
        if bed >= wake:
            bed = wake
    return bed

# 原入睡 23:30，下限 22:00（更早）-> 不推
f_early = datetime(2026, 1, 1) + timedelta(minutes=22*60)
check("延后：下限早于入睡点不推", apply_floor(b, wk, f_early) == b, apply_floor(b, wk, f_early))

# 下限 23:55（更晚）-> 推
f_late = datetime(2026, 1, 1) + timedelta(minutes=23*60+55)
check("延后：下限晚于入睡点才推", apply_floor(b, wk, f_late).minute == 55)

# 剩余睡眠不足 1 小时时保持原床点（不产生零/负睡眠）
def apply_safe(bed, wake, floor_dt, min_hours=1.0):
    if floor_dt is None or bed.timestamp() >= floor_dt.timestamp():
        return bed
    if (wake - floor_dt).total_seconds() >= min_hours * 3600:
        return floor_dt
    return bed

b4, wk4 = window(23*60+30, 7*60+30)
# 场景 06:50 结束（+10 = 07:00），只剩 30 分钟 -> 保持原床点
f_tight = datetime(2026, 1, 2) + timedelta(minutes=7*60)
check("延后：剩余不足 1h 保持原床点", apply_safe(b4, wk4, f_tight) == b4,
      apply_safe(b4, wk4, f_tight))
# 场景 05:00 结束（+10 = 05:10），剩 2h20 -> 正常推迟
f_ok = datetime(2026, 1, 2) + timedelta(minutes=5*60+10)
check("延后：剩余充足正常推迟", apply_safe(b4, wk4, f_ok) == f_ok)

# 跨零点入睡：00:30 入睡 / 08:00 起床
bc, wkc = window(0*60+30, 8*60)
check("跨零点：入睡点在次日凌晨", bc.day == 2 and bc.hour == 0 and bc.minute == 30, bc)
check("跨零点：睡眠时长正确", (wkc - bc).total_seconds() == 7.5*3600, wkc-bc)
# 凌晨 00:25 结束 -> 00:35 入睡
f_mid = datetime(2026, 1, 2) + timedelta(minutes=35)
check("跨零点：凌晨结束可推迟",
      apply_safe(bc, wkc, f_mid) == f_mid, apply_safe(bc, wkc, f_mid))

print(f"\n--- fish_heart_fixed 判定: {ok}/{total} ---")
sys.exit(0 if ok == total else 1)
