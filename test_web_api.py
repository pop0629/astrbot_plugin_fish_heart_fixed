#!/usr/bin/env python3
"""真实执行接口的测试：桩掉 AstrBot 依赖，直接调 _web_set_desire / _web_set_sleep。

与 test_pause_confirm.py 的区别：
那个是源码字符串检查，这个是真的 import main 并调用方法，
能抓出「接口写错」「参数读不到」「返回结构不对」这类运行时问题。
"""

import asyncio
import importlib.util
import os
import sys
import types

SRC_DIR = "/var/minis/workspace/fh_fixed"
MAIN = os.path.join(SRC_DIR, "main.py")

ok = 0
total = 0


def check(name, cond, detail=None):
    global ok, total
    total += 1
    if cond:
        ok += 1
        print(f"PASS  {name}")
    else:
        print(f"FAIL  {name}  {detail!r}")


# ---------------- 桩：AstrBot 依赖 ----------------

def _install_stubs():
    """造出 main.py import 时需要的 astrbot 模块。"""
    ab = types.ModuleType("astrbot")
    api = types.ModuleType("astrbot.api")
    ev = types.ModuleType("astrbot.api.event")
    star = types.ModuleType("astrbot.api.star")

    class _Logger:
        def info(self, *a, **k):
            pass

        def warning(self, *a, **k):
            pass

        def debug(self, *a, **k):
            pass

        def error(self, *a, **k):
            pass

    api.logger = _Logger()

    class AstrMessageEvent:
        pass

    class _Filter:
        def command(self, *a, **k):
            def deco(fn):
                return fn

            return deco

        def on_llm_request(self, *a, **k):
            def deco(fn):
                return fn

            return deco

        def event_message_type(self, *a, **k):
            def deco(fn):
                return fn

            return deco

        def __getattr__(self, name):
            # 其余 filter 装饰器（on_llm_response / on_decorating_result 等）
            # 统一做成透传装饰器
            def any_deco(*a, **k):
                if a and callable(a[0]) and not k:
                    return a[0]

                def deco(fn):
                    return fn

                return deco

            return any_deco

    ev.AstrMessageEvent = AstrMessageEvent
    ev.filter = _Filter()

    class Context:
        pass

    class Star:
        def __init__(self, context=None, config=None):
            self.context = context
            self.cfg = config or {}

    star.Context = Context
    star.Star = Star

    mc = types.ModuleType("astrbot.api.message_components")

    class Plain:
        def __init__(self, text=""):
            self.text = text

        def __repr__(self):
            return f"Plain({self.text!r})"

    mc.Plain = Plain

    mer = types.ModuleType("astrbot.core.message.message_event_result")

    class MessageChain:
        def __init__(self, chain=None):
            self.chain = chain or []

    mer.MessageChain = MessageChain

    st_tools = types.ModuleType("astrbot.core.star.star_tools")

    class StarTools:
        @classmethod
        def get_data_dir(cls, name=None):
            import pathlib
            p = pathlib.Path("/tmp/fh_test_data") / (name or "x")
            p.mkdir(parents=True, exist_ok=True)
            return p

    st_tools.StarTools = StarTools

    agent_msg = types.ModuleType("astrbot.core.agent.message")

    class TextPart:
        def __init__(self, text=""):
            self.text = text

    agent_msg.TextPart = TextPart

    for name, m in (
        ("astrbot.api", api),
        ("astrbot.api.event", ev),
        ("astrbot.api.star", star),
        ("astrbot.api.message_components", mc),
        ("astrbot.core", types.ModuleType("astrbot.core")),
        ("astrbot.core.message", types.ModuleType("astrbot.core.message")),
        ("astrbot.core.message.message_event_result", mer),
        ("astrbot.core.star", types.ModuleType("astrbot.core.star")),
        ("astrbot.core.star.star_tools", st_tools),
        ("astrbot.core.agent", types.ModuleType("astrbot.core.agent")),
        ("astrbot.core.agent.message", agent_msg),
    ):
        sys.modules[name] = m

    sys.modules["astrbot"] = ab
    ab.api = api
    ab.core = sys.modules["astrbot.core"]
    api.logger = api.logger

    def _register(*a, **k):
        def deco(cls):
            return cls

        return deco

    star.register = _register


_install_stubs()


def load_plugin():
    """按包的方式加载插件（有相对导入）。"""
    pkg_name = "fh_test_pkg"
    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = [SRC_DIR]
    sys.modules[pkg_name] = pkg
    spec = importlib.util.spec_from_file_location(
        f"{pkg_name}.main", MAIN
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[f"{pkg_name}.main"] = mod
    spec.loader.exec_module(mod)
    return mod


def make_plugin(mod, tmpdir):
    """构造插件实例，把状态文件指到临时目录。"""
    inst = mod.ChatExportPlugin.__new__(mod.ChatExportPlugin) \
        if hasattr(mod, "ChatExportPlugin") else None
    return inst


def build_instance(mod, tmpdir):
    cls = None
    for name in dir(mod):
        obj = getattr(mod, name)
        if isinstance(obj, type) and obj.__module__.endswith("main"):
            if hasattr(obj, "_web_set_desire"):
                cls = obj
                break
    assert cls is not None, "找不到含 _web_set_desire 的类"

    inst = cls.__new__(cls)
    inst.context = None
    inst.cfg = {
        "sleep": {"enabled": True, "bedtime": "23:30", "wake": "07:30"},
        "desire": {},
    }
    inst.state_path = os.path.join(tmpdir, "state.json")
    inst.state = mod.new_state()
    inst.state["umo"] = "test"
    return inst


async def main():
    import tempfile

    mod = load_plugin()
    tmp = tempfile.mkdtemp()
    inst = build_instance(mod, tmp)
    print(f"插件类: {type(inst).__name__}")
    print(f"状态文件: {inst.state_path}")
    print()

    # ---------------- 欲 ----------------
    r = await inst._web_set_desire(value="85")
    check("欲：返回 ok", r.get("ok") is True, r)
    check("欲：写入 85", abs(float(inst.state["desire"]) - 85.0) < 0.01,
          inst.state["desire"])
    check("欲：自动唤醒", inst.state["desire_awakened"] is True)
    check("欲：返回 data.desire",
          r.get("data", {}).get("desire") is not None,
          list(r.get("data", {}).keys())[:5])
    check("欲：落盘",
          os.path.exists(inst.state_path), inst.state_path)

    r = await inst._web_set_desire(value=200)
    check("欲：超上限钳到 100",
          abs(float(inst.state["desire"]) - 100.0) < 0.01,
          inst.state["desire"])

    r = await inst._web_set_desire(value=-5)
    check("欲：低于下限钳到 0",
          abs(float(inst.state["desire"])) < 0.01, inst.state["desire"])

    r = await inst._web_set_desire(value="abc")
    check("欲：非数字报错", r.get("ok") is False, r)

    r = await inst._web_set_desire()
    check("欲：缺参数报错", r.get("ok") is False, r)

    # ---------------- 作息 ----------------
    inst.state["desire"] = 50.0
    before_desire = float(inst.state["desire"])

    r = await inst._web_set_sleep(bedtime="01:00", wake="09:00")
    check("作息：返回 ok", r.get("ok") is True, r)
    ov = inst.state.get("sleep_override") or {}
    check("作息：写入覆盖", ov.get("bedtime") == "01:00", ov)
    check("作息：起床写入", ov.get("wake") == "09:00", ov)
    check("作息：带 day", bool(ov.get("day")), ov)
    check("作息：不碰欲",
          abs(float(inst.state["desire"]) - before_desire) < 0.01,
          inst.state["desire"])
    check("作息：不写配置默认值",
          inst.cfg["sleep"]["bedtime"] == "23:30",
          inst.cfg["sleep"]["bedtime"])

    # 读取优先级：覆盖优先
    b = inst._sleep_clock("bedtime")
    w = inst._sleep_clock("wake")
    check("作息：读取命中覆盖", b == (1, 0), b)
    check("作息：起床命中覆盖", w == (9, 0), w)

    # 非法时间
    r = await inst._web_set_sleep(bedtime="25:99")
    check("作息：非法时间拒绝", r.get("ok") is False, r)

    # 相同时间
    r = await inst._web_set_sleep(bedtime="09:00", wake="09:00")
    check("作息：相同时间拒绝", r.get("ok") is False, r)

    # 跨作息日失效
    ov_day = inst.state["sleep_override"]["day"]
    inst.state["sleep_override"]["day"] = "1999-01-01"
    b2 = inst._sleep_clock("bedtime")
    check("作息：过期回落默认", b2 == (23, 30), b2)

    # 只改入睡，起床回落默认
    inst.state["sleep_override"] = {}
    r = await inst._web_set_sleep(bedtime="02:00")
    check("作息：只改入睡", r.get("ok") is True, r)
    ov = inst.state.get("sleep_override") or {}
    check("作息：只含 bedtime", "wake" not in ov, ov)
    check("作息：起床走默认", inst._sleep_clock("wake") == (7, 30))

    # 开关是长期配置
    r = await inst._web_set_sleep(enabled="0")
    check("作息：开关写入配置",
          inst.cfg["sleep"]["enabled"] is False,
          inst.cfg["sleep"]["enabled"])

    print(f"\n--- 接口执行: {ok}/{total} ---")
    return ok == total


if __name__ == "__main__":
    sys.exit(0 if asyncio.run(main()) else 1)
