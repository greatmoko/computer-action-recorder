# -*- coding: utf-8 -*-
"""调整功能：把录制事件转换成可编辑的「操作」按钮的纯逻辑。

本模块只做与界面无关的计算：事件 -> 中文按钮名、按钮配色、可编辑字段、
改键名时重新解析虚拟键码。不含任何 tkinter 代码，便于单测。
"""
from pynput import keyboard as _kb

# 鼠标类按钮配色（蓝）
MOUSE_COLORS = ("#cfe0ff", "#1a2a5e")
# 键盘类按钮配色（绿）
KEY_COLORS = ("#cfe8cf", "#1a3d1a")
# 鼠标移动按钮配色（灰，默认被过滤不显示，仅当勾选「显示鼠标移动」才出现）
MOVE_COLORS = ("#e6e6e6", "#555555")

_BUTTON_NAMES = {"left": "左键", "right": "右键", "middle": "中键"}

# 修饰键 -> 完整可读名称（区分左右，便于识别）
_KEY_ALIAS = {
    "ctrl": "ctrl", "ctrl_l": "ctrl-left", "ctrl_r": "ctrl-right",
    "alt": "alt", "alt_l": "alt-left", "alt_r": "alt-right", "alt_gr": "alt-gr",
    "shift": "shift", "shift_l": "shift-left", "shift_r": "shift-right",
    "cmd": "cmd", "cmd_l": "cmd-left", "cmd_r": "cmd-right",
}


def key_label(keyname):
    """按键名 -> 可显示的完整名称。

    Ctrl+字母录制时可能留下 \\x01-\\x1A 控制字符，还原为 a-z；
    其余不可打印字符给十六进制，避免显示‘□’。
    """
    if not isinstance(keyname, str):
        return "?" if keyname is None else str(keyname)
    name = _KEY_ALIAS.get(keyname, keyname)
    if len(name) == 1:
        code = ord(name)
        if 1 <= code <= 26:  # Ctrl+A .. Ctrl+Z -> a .. z
            return chr(code + 64).lower()
        return name if name.isprintable() else "0x%02X" % code
    # 多字符键名（如 ctrl-left / enter / f8 / tab）
    return name if name.isprintable() else "0x%02X" % ord(name[0])


def event_label(ev):
    """单个事件 -> 中文按钮名（如 `鼠标左键按下 (200,200)`、`按下 Enter`）。"""
    typ = ev.get("type")
    if typ in ("mouse_down", "mouse_up"):
        btn = _BUTTON_NAMES.get(ev.get("button"), ev.get("button", "?"))
        verb = "按下" if typ == "mouse_down" else "松开"
        return "鼠标%s%s (%s,%s)" % (btn, verb, ev.get("x", "?"), ev.get("y", "?"))
    if typ == "wheel":
        dy = ev.get("dy", 0)
        return "滚轮 %+d" % dy if isinstance(dy, int) else "滚轮 %s" % dy
    if typ == "mouse_move":
        return "鼠标移动 (%s,%s)" % (ev.get("x", "?"), ev.get("y", "?"))
    if typ == "key_down":
        return "按下 %s" % key_label(ev.get("key"))
    if typ == "key_up":
        return "松开 %s" % key_label(ev.get("key"))
    return str(typ)


def event_color(ev):
    """事件 -> (背景色, 前景色)，区分鼠标类与键盘类。"""
    typ = ev.get("type")
    if typ == "mouse_move":
        return MOVE_COLORS
    if typ in ("mouse_down", "mouse_up", "wheel"):
        return MOUSE_COLORS
    if typ.startswith("key"):
        return KEY_COLORS
    return MOVE_COLORS


def edit_fields(ev):
    """事件 -> 可编辑字段列表 [(字段名, 中文名, 控件类型)]。

    控件类型：
        int    —— 整数值（毫秒 / 坐标 / 滚轮量 / 虚拟键码）
        text   —— 文本（按键名称）
        button —— 鼠标按钮名（left / right / middle 下拉）
    """
    typ = ev.get("type")
    spec = [("delay_ms", "间隔(毫秒)", "int")]
    if typ in ("mouse_down", "mouse_up", "wheel", "mouse_move"):
        spec.append(("x", "X 坐标", "int"))
        spec.append(("y", "Y 坐标", "int"))
        if typ == "wheel":
            spec.append(("dy", "滚动量", "int"))
        if typ in ("mouse_down", "mouse_up"):
            spec.append(("button", "鼠标按键", "button"))
    elif typ in ("key_down", "key_up"):
        spec.append(("key", "按键名称", "text"))
        spec.append(("vk", "虚拟键码", "int"))
    return spec


def resolve_vk(name):
    """按键名称字符串 -> 虚拟键码；无法解析返回 None。

    供「编辑后按键名字被改动」时尽量重算 vk，保证回放时能命中该键。
    特殊键（如 enter / f8）可直接识别；字母 / 数字键按其虚拟键码映射；
    纯数字字符串当作 vk 兜底。
    """
    if not name:
        return None
    try:
        k = getattr(_kb.Key, name, None)
        if k is not None:
            return getattr(k.value, "vk", None)
        if len(name) == 1:
            ch = name
            if "a" <= ch <= "z":
                return ord(ch.upper())
            if "0" <= ch <= "9":
                return ord(ch)
        if name.isdigit():
            return int(name)
    except Exception:
        pass
    return None
