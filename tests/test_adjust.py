# -*- coding: utf-8 -*-
"""调整功能纯逻辑测试：中文按钮名、配色、可编辑字段、键名->虚拟键码。"""
import os
import sys

sys.path.insert(0, os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")))

from computer_action_recorder import adjust as adj

print("=== 1) 模块导入 OK ===")

# --- 中文按钮名 ---
cases = [
    ({"type": "mouse_down", "button": "left", "x": 200, "y": 300},
     "鼠标左键按下 (200,300)"),
    ({"type": "mouse_up", "button": "right", "x": 100, "y": 50},
     "鼠标右键松开 (100,50)"),
    ({"type": "mouse_down", "button": "middle", "x": 5, "y": 6},
     "鼠标中键按下 (5,6)"),
    ({"type": "wheel", "dy": 3}, "滚轮 +3"),
    ({"type": "wheel", "dy": -1}, "滚轮 -1"),
    ({"type": "mouse_move", "x": 10, "y": 20}, "鼠标移动 (10,20)"),
    ({"type": "key_down", "key": "enter"}, "按下 enter"),
    ({"type": "key_up", "key": "f8"}, "松开 f8"),
    ({"type": "key_down", "key": "ctrl_l"}, "按下 ctrl-left"),
    ({"type": "key_down", "key": "alt_r"}, "按下 alt-right"),
    ({"type": "key_down", "key": "\x13"}, "按下 s"),   # Ctrl+S 控制字符还原为 s
    ({"type": "key_down", "key": "\x03"}, "按下 c"),   # Ctrl+C
    ({"type": "key_down", "key": "\x16"}, "按下 v"),   # Ctrl+V
    ({"type": "key_up", "key": None}, "松开 ?"),
]
for ev, want in cases:
    got = adj.event_label(ev)
    assert got == want, "label 不符: %r -> %r (期望 %r)" % (ev, got, want)
print("=== 2) event_label 中文按钮名 OK ===")

# --- 完整按键名 + 控制字符处理 ---
assert adj.key_label("ctrl_l") == "ctrl-left"
assert adj.key_label("shift_r") == "shift-right"
assert adj.key_label("enter") == "enter"
assert adj.key_label("a") == "a"
assert adj.key_label("\x13") == "s"
assert adj.key_label("\x03") == "c"
assert adj.key_label("\x16") == "v"
assert adj.key_label(None) == "?"
print("=== 2b) key_label 完整名/控制字符 OK ===")

# --- 配色：鼠标类蓝 / 键盘类绿 / 移动灰 ---
assert adj.event_color({"type": "mouse_down"}) == adj.MOUSE_COLORS
assert adj.event_color({"type": "mouse_up"}) == adj.MOUSE_COLORS
assert adj.event_color({"type": "wheel"}) == adj.MOUSE_COLORS
assert adj.event_color({"type": "key_down"}) == adj.KEY_COLORS
assert adj.event_color({"type": "key_up"}) == adj.KEY_COLORS
assert adj.event_color({"type": "mouse_move"}) == adj.MOVE_COLORS
assert adj.MOUSE_COLORS != adj.KEY_COLORS, "鼠标类与键盘类必须不同颜色"
print("=== 3) event_color 配色 OK ===")

# --- 可编辑字段 ---
assert adj.edit_fields({"type": "mouse_down"}) == [
    ("delay_ms", "间隔(毫秒)", "int"),
    ("x", "X 坐标", "int"),
    ("y", "Y 坐标", "int"),
    ("button", "鼠标按键", "button"),
]
assert adj.edit_fields({"type": "wheel"}) == [
    ("delay_ms", "间隔(毫秒)", "int"),
    ("x", "X 坐标", "int"),
    ("y", "Y 坐标", "int"),
    ("dy", "滚动量", "int"),
]
assert adj.edit_fields({"type": "key_down"}) == [
    ("delay_ms", "间隔(毫秒)", "int"),
    ("key", "按键名称", "text"),
    ("vk", "虚拟键码", "int"),
]
print("=== 4) edit_fields 可编辑字段 OK ===")

# --- 键名 -> 虚拟键码 ---
assert adj.resolve_vk("enter") == 13
assert adj.resolve_vk("f8") == 119
assert adj.resolve_vk("a") == 65
assert adj.resolve_vk("65") == 65
assert adj.resolve_vk("") is None
assert adj.resolve_vk(None) is None
print("=== 5) resolve_vk 键名->虚拟键码 OK ===")

print("\nALL TESTS PASSED")
