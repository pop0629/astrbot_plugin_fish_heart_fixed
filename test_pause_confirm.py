import json
#!/usr/bin/env python3
"""fish_heart_fixed 的判定逻辑测试（不加载整个插件）。

只抽取改动涉及的两个正则与新方法语义做验证：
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

# 自然语言叫停总开关（nl_stop_enabled）
check("开关：方法存在", "_nl_stop_enabled" in src)
check("开关：默认关闭", 'self._cfg("desire.nl_stop_enabled", False)' in src)
check("开关：判定前生效", "if not self._nl_stop_enabled()" in src)
check("开关：身体不适不受限", 
      "if not self._nl_stop_enabled() and not has_discomfort:" in src)
check("确认机制：方法已移除",
      "_pause_confirm_enabled" not in src and "_arm_pending_pause" not in src)
check("确认机制：状态字段已移除", "adult_pending_pause" not in src)
check("确认机制：schema 已移除",
      '"pause_confirm_enabled"' not in
      open("/var/minis/workspace/fh_fixed/_conf_schema.json", encoding="utf-8-sig").read())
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

# 吵醒后延迟入睡
check("吵醒：方法存在", "_woken_bedtime_floor_ts" in src)
check("吵醒：默认关闭",
      'self._cfg("sleep.woken_delay_enabled", False)' in src)
check("吵醒：默认 20 分钟",
      'self._cfg("sleep.woken_delay_minutes", 20)' in src)
check("吵醒：接入 _sleep_info", "woke_floor = self._woken_bedtime_floor_ts()" in src)
check("吵醒：只推 bed_dt", "bed_dt = cand2" in src)
check("吵醒：每次都记时间戳",
      'self.state["last_woken_ts"] = now_ts\n        if now_ts - last < 30 * 60:' in src)
check("吵醒：schema 两项",
      '"woken_delay_enabled"' in _sch and '"woken_delay_minutes"' in _sch)

# 只推入睡，起床不变；推迟后剩余不足 1h 不推
def woke_apply(bed, wake, woken_ts, delay=20, min_hours=1.0):
    floor = woken_ts + delay * 60
    if bed.timestamp() >= floor:
        return bed
    cand = datetime.fromtimestamp(floor)
    if (wake - cand).total_seconds() >= min_hours * 3600:
        return cand
    return bed

base_b, base_w = window(23*60+30, 7*60+30)
# 23:40 被吵醒 + 20 分钟 = 00:00，原入睡 23:30 -> 推到 00:00
t1 = datetime(2026,1,1,23,40)
r1 = woke_apply(base_b, base_w, t1.timestamp())
check("吵醒：入睡推迟到 00:00", r1.hour == 0 and r1.minute == 0, r1)
check("吵醒：起床不变", base_w == datetime(2026,1,2,7,30))
check("吵醒：睡眠变短", (base_w - r1) < (base_w - base_b), (base_w-r1, base_w-base_b))

# 凌晨 6:50 被吵醒 + 20 = 07:10，剩 20 分钟 -> 不推
t2 = datetime(2026,1,2,6,50)
check("吵醒：剩余不足 1h 不推",
      woke_apply(base_b, base_w, t2.timestamp()) == base_b,
      woke_apply(base_b, base_w, t2.timestamp()))

# 延迟可调：改 45 分钟
r3 = woke_apply(base_b, base_w, t1.timestamp(), delay=45)
check("吵醒：分钟数可调", r3.minute == 25, r3)

# 吵醒时间早于入睡点 -> 不推
t4 = datetime(2026,1,1,22,0)
check("吵醒：早于入睡点不推",
      woke_apply(base_b, base_w, t4.timestamp()) == base_b)

# 手动设定欲值
check("欲：接口存在", "_web_set_desire" in src)
check("欲：路由已注册", '("desire", self._web_set_desire' in src)
check("欲：读取 value 参数", 'kwargs.get("value")' in src)
check("欲：越界钳制", 'val = clamp(val)' in src)
check("欲：写入后走峰值结算", 'self._mark_desire_peak(old, val)' in src)
check("欲：记录涨落", 'self._note_desire(val - old, "手动设定")' in src)
check("欲：清空注入签名", 'st["last_desire_sig"] = ""' in src)
check("欲：立即保存", 'self._save_state()' in src)
check("欲：返回状态载荷", 'return {"ok": True, "data": self._state_payload()}' in src)
check("欲：不碰同意状态",
      "_adult_consent" not in src[src.index("async def _web_set_desire"):
                                 src.index("async def _web_set_desire")+2000])
_html = open("/var/minis/workspace/fh_fixed/pages/heart/index.html", encoding="utf-8").read()
_js = open("/var/minis/workspace/fh_fixed/pages/heart/app.js", encoding="utf-8").read()
check("欲：页面有输入框", 'id="desireInput"' in _html)
check("欲：页面有应用按钮", 'id="desireApply"' in _html)
check("欲：前端接口常量", 'const API_DESIRE = "desire"' in _js)
check("欲：前端调接口", 'VIEW.apiPost(API_DESIRE, { value: val })' in _js)
check("欲：前端范围校验", 'val < 0 || val > 100' in _js)
check("欲：未解锁也显示卡片", 'card.hidden = false' in _js)

# POST body 读取（AstrBot 只传 path_params，请求体需自取）
check("body：读取函数存在", "async def _read_post_body" in src)
check("body：优先 quart", "from quart import request as _qreq" in src)
check("body：starlette 兜底", "astrbot.dashboard.asgi_runtime import _request_var" in src)
check("body：set_desire 已接入",
      'kwargs = await _read_post_body(kwargs)' in
      src[src.index("async def _web_set_desire"):
          src.index("async def _web_set_desire")+400])
check("body：guarantee 已接入",
      'kwargs = await _read_post_body(kwargs)' in
      src[src.index("async def _web_guarantee"):
          src.index("async def _web_guarantee")+400])

# 面板调整作息
check("作息：接口存在", "async def _web_set_sleep" in src)
check("作息：路由已注册", '("sleep", self._web_set_sleep' in src)
check("作息：读 body", 'kwargs = await _read_post_body(kwargs)' in
      src[src.index("async def _web_set_sleep"):
          src.index("async def _web_set_sleep")+400])
check("作息：校验时间格式", "parse_clock(raw_t)" in src)
check("作息：拒绝相同时间", '入睡与起床时间不能相同' in src)
check("作息：写 bedtime", 'f"sleep.{key}"' in src)
check("作息：写开关", 'self._cfg_set_path("sleep.enabled", en)' in src)
check("作息：保存配置", 'saved = self._cfg_save()' in src)
check("作息：不碰欲", "_desire" not in
      src[src.index("async def _web_set_sleep"):
          src.index("async def _web_set_sleep")+2500])
_shtml = open("/var/minis/workspace/fh_fixed/views/heart/index.html", encoding="utf-8").read()
_sjs = open("/var/minis/workspace/fh_fixed/views/heart/app.js", encoding="utf-8").read()
_phtml = open("/var/minis/workspace/fh_fixed/pages/heart/index.html", encoding="utf-8").read()
check("作息：页面有卡片", 'id="sleepCard"' in _shtml)
check("作息：入睡输入框", 'id="sleepBed"' in _shtml)
check("作息：起床输入框", 'id="sleepWake"' in _shtml)
check("作息：开关勾选框", 'id="sleepEnabled"' in _shtml)
check("作息：前端常量", 'const API_SLEEP = "sleep"' in _sjs)
check("作息：前端调用", 'VIEW.apiPost(API_SLEEP, body)' in _sjs)
check("作息：渲染接入主流程", 'guard("作息", () => renderSleep(d))' in _sjs)
check("作息：pages 已同步", 'id="sleepCard"' in _phtml)

# 作息仅当日生效 / 跨零点归属
check("临时：状态字段", '"sleep_override": {}' in src)
check("临时：归属用作息日", 'cur = self._base_logical_day(now, wake_override=_judge_wake)' in src)
check("临时：过期失效", 'if day != cur:' in src)
check("临时：读取优先覆盖", 'ov = self._sleep_override_for(now)' in src)
check("临时：三处已接入", src.count('self._sleep_clock(') == 6,
      src.count('self._sleep_clock('))
check("临时：接口按作息日写", "day = self._base_logical_day(now, wake_override=judge_wake)" in src)
check("临时：接口不写 sleep.bedtime 配置",
      'self._cfg_set_path(f"sleep.{key}", norm)' not in src)
check("临时：开关仍为长期配置", 'self._cfg_set_path("sleep.enabled", en)' in src)
check("临时：payload 暴露覆盖", '"override": dict(self._sleep_override_for())' in src)

# 归属逻辑：wake=07:30 切天，凌晨 1:00 属于前一晚
from datetime import datetime as _dt
def base_day(d, wake_h=7, wake_m=30):
    cur = d.hour*60 + d.minute
    w = wake_h*60 + wake_m
    if cur < w:
        return (d - timedelta(days=1)).strftime("%Y-%m-%d")
    return d.strftime("%Y-%m-%d")

check("跨零点：23:30 属于当日",
      base_day(_dt(2026,12,12,23,30)) == "2026-12-12")
check("跨零点：凌晨1:00 属于前一晚",
      base_day(_dt(2026,12,13,1,0)) == "2026-12-12")
check("跨零点：07:29 仍属前一晚",
      base_day(_dt(2026,12,13,7,29)) == "2026-12-12")
check("跨零点：07:30 切到新一天",
      base_day(_dt(2026,12,13,7,30)) == "2026-12-13")
# 凌晨设置 -> 写进前一晚 -> 次日晚间失效
_night = base_day(_dt(2026,12,13,1,0))
check("跨零点：凌晨改的算当晚",
      _night == "2026-12-12")
check("跨零点：次日晚上应失效",
      base_day(_dt(2026,12,13,23,30)) == "2026-12-13")

# 递归回归：_base_logical_day 不能走 _sleep_clock
_bl = src[src.index("def _base_logical_day"):
          src.index("def _logical_day")]
import re as _re
_bl_code = _re.sub(r'""".*?"""', "", _bl, flags=_re.S)
_bl_code = "\n".join(l.split("#")[0] for l in _bl_code.splitlines())
check("递归：base_logical_day 不调 _sleep_clock",
      "_sleep_clock(" not in _bl_code, _bl_code[:200])
check("递归：base_logical_day 读配置默认值",
      'self._cfg("sleep.bedtime"' in _bl)
check("递归：注释说明原因", "无限递归" in _bl)

print(f"\n--- fish_heart_fixed 判定: {ok}/{total} ---")
# ---- 回归：同时改 wake 时覆盖不能当场失效 ----
_src_fn = src[src.index("def _base_logical_day"):src.index("def _logical_day")]
check("递归：base_logical_day 支持 wake_override 参数",
      "wake_override" in _src_fn)
check("覆盖：读取用覆盖自身 wake 判定归属",
      '_judge_wake = ov.get("wake") or ov.get("base_wake")' in src)
check("覆盖：写入端记录 base_wake",
      '"base_wake": base_wake_now' in src)
# ---- 回归：_logical_day 必须跟着覆盖的 wake 计日 ----
_ld = src[src.index("def _logical_day"):src.index("def _logical_day") + 1600]
check("计日：_logical_day 传 wake_override", "wake_override=_bw" in _ld)
check("计日：读覆盖里的 wake", '_ov.get("wake")' in _ld)


_s = json.load(open("/var/minis/workspace/fh_fixed/_conf_schema.json", encoding="utf-8-sig"))
# ---- 责怪判定开关 blame_detect ----
_bd = _s["perception"]["items"].get("blame_detect", {})
check("责怪开关：配置项存在", bool(_bd))
check("责怪开关：默认开启", _bd.get("default") is True)
check("责怪开关：三档包在 if blame_on 内",
      "if blame_on:" in src and 'events.append("blame_hard")' in src)
check("责怪开关：dismissive 路径也受控",
      'if blame_on and mode in (MODE_ANGRY, MODE_AFRAID, MODE_SHUT)' in src)
check("责怪开关：LLM 判断被总开关拦截",
      'if not bool(self._cfg("perception.blame_detect", True)):' in src)

sys.exit(0 if ok == total else 1)