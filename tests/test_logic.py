# -*- coding: utf-8 -*-
"""核心逻辑测试：key 编解码、文件格式往返、v1->v2 转换、回放取消路径、键盘注入。"""
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")))

from computer_action_recorder import format as fmt
from computer_action_recorder import player as player_mod
from computer_action_recorder import recorder as rec_mod
from pynput import keyboard

print("=== 1) 模块导入 OK ===")

# --- key 描述 编解码 往返 ---
samples = [
    keyboard.Key.f8,
    keyboard.Key.enter,
    keyboard.Key.shift,
    keyboard.Key.ctrl,
    keyboard.Key.space,
    keyboard.KeyCode.from_char("a"),
    keyboard.KeyCode.from_vk(65),
]
for k in samples:
    d = rec_mod.key_desc(k)
    back = player_mod.Player._to_pynput_key(d)
    ok = back is not None
    print("   %-20r -> %-45s -> %r  %s" % (k, d, back, "OK" if ok else "FAIL"))
    assert ok, "无法还原 key: %r" % k
print("=== 2) key 编解码往返 OK ===")

# --- Ctrl+字母：控制字符应还原为字母名 ---
for raw, want_key in (
    (keyboard.KeyCode(vk=0x43, char="\x03"), "c"),
    (keyboard.KeyCode(vk=0x56, char="\x16"), "v"),
    (keyboard.KeyCode(vk=None, char="\x03"), "c"),  # 无 vk 时按控制字符映射
):
    d = rec_mod.key_desc(raw)
    assert d["key"] == want_key, "Ctrl 字母还原失败: %r -> %r (期望 %r)" % (raw, d, want_key)
    assert d.get("char") == want_key
    print("   Ctrl+%s: %r -> %s" % (want_key.upper(), raw, d))
print("=== 2b) Ctrl+C / Ctrl+V 键名还原 OK ===")

# --- 文件格式 保存/加载 往返 (v2) ---
data = fmt.build([
    {"type": "mouse_down", "button": "left", "x": 100, "y": 200, "delay_ms": 0},
    {"type": "mouse_up", "button": "left", "x": 100, "y": 200, "delay_ms": 120},
    {"type": "key_down", "key": "enter", "vk": 13, "delay_ms": 50},
], 1920, 1080)
p = os.path.join(tempfile.gettempdir(), "_mh_test.mhrec")
fmt.save(data, p)
loaded = fmt.load(p)
assert loaded == data, "save/load 不一致"
os.remove(p)
print("=== 3) 文件格式往返(v2) OK ===")

# --- v1 老格式(缩写) 自动转换为 v2 ---
v1 = {"format": 1, "screen_w": 1920, "screen_h": 1080, "events": [
    {"k": "md", "b": "l", "x": 1, "y": 2, "d": 5},
    {"k": "kd", "name": "enter", "vk": 13, "d": 6},
    {"k": "mu", "b": "r", "x": 3, "y": 4, "d": 7},
    {"k": "mw", "x": 8, "y": 9, "dy": -3, "d": 8},
    {"k": "ku", "char": "a", "vk": 65, "d": 9},
]}
p2 = os.path.join(tempfile.gettempdir(), "_mh_v1.mhrec")
fmt.save(v1, p2)
loaded2 = fmt.load(p2)
assert loaded2["format"] == 2
evs = loaded2["events"]
assert evs[0] == {"type": "mouse_down", "button": "left", "x": 1, "y": 2, "delay_ms": 5}, evs[0]
assert evs[1] == {"type": "key_down", "key": "enter", "vk": 13, "delay_ms": 6}, evs[1]
assert evs[2] == {"type": "mouse_up", "button": "right", "x": 3, "y": 4, "delay_ms": 7}, evs[2]
assert evs[3] == {"type": "wheel", "x": 8, "y": 9, "dy": -3, "delay_ms": 8}, evs[3]
assert evs[4] == {"type": "key_up", "key": "a", "char": "a", "vk": 65, "delay_ms": 9}, evs[4]
os.remove(p2)
print("=== 4) v1 老格式自动转换 OK ===")

# --- 回放：倒计时 + 取消路径（不注入任何东西） ---
player = player_mod.Player()
data2 = fmt.build(
    [{"type": "key_down", "key": "f13", "vk": 0x7C, "delay_ms": 20},
     {"type": "key_up", "key": "f13", "vk": 0x7C, "delay_ms": 30}], 1920, 1080)


def run():
    player.play(data2, speed=1.0, loops=1, pre_delay=1.5)


t = threading.Thread(target=run)
t.start()
time.sleep(0.3)
player.cancel()
t.join(timeout=3)
assert not t.is_alive(), "回放线程未退出"
print("=== 5) 回放倒计时+取消路径 OK ===")

# --- 回放：真实键盘注入（F13 在绝大多数程序里无副作用） ---
player2 = player_mod.Player()
data3 = fmt.build(
    [{"type": "key_down", "key": "f13", "vk": 0x7C, "delay_ms": 40},
     {"type": "key_up", "key": "f13", "vk": 0x7C, "delay_ms": 40},
     {"type": "key_down", "key": "f13", "vk": 0x7C, "delay_ms": 40},
     {"type": "key_up", "key": "f13", "vk": 0x7C, "delay_ms": 40}], 1920, 1080)
stages = []


def run2():
    player2.play(data3, speed=1.0, loops=1,
                 on_stage=lambda m: stages.append(m))


t2 = threading.Thread(target=run2)
t2.start()
t2.join(timeout=5)
assert not t2.is_alive(), "注入线程未退出"
assert not player2.is_cancelled()
print("   阶段回调: %s" % stages)
print("=== 6) 回放键盘注入 OK ===")

# --- 回放：mouse_move 移动鼠标 ---
player3 = player_mod.Player()
player3._dispatch({"type": "mouse_move", "x": 321, "y": 654, "delay_ms": 0}, None)
x, y = player3._mouse.position
assert (round(x), round(y)) == (321, 654), (x, y)
# 带坐标缩放的移动
player3._dispatch({"type": "mouse_move", "x": 100, "y": 100, "delay_ms": 0},
                  (2.0, 2.0))
x, y = player3._mouse.position
assert (round(x), round(y)) == (200, 200), (x, y)
print("=== 7) 回放 mouse_move（含缩放） OK ===")

print("\nALL TESTS PASSED")
