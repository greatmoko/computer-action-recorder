# -*- coding: utf-8 -*-
"""快捷键模块测试：解析、序列化、展示、默认配置、vk/char 匹配一致性。"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")))

from computer_action_recorder import hotkeys as hk
from pynput import keyboard

print("=== 1) parse / base_name / describe ===")
cases = [
    ("f8", (), "f8"),
    ("F8", (), "f8"),
    (" ctrl+f8 ", ("ctrl",), "ctrl+f8"),
    ("shift+alt+f1", ("alt", "shift"), "alt+shift+f1"),
    ("a", (), "a"),
    ("enter", (), "enter"),
    ("ctrl+enter", ("ctrl",), "ctrl+enter"),
]
for s, exp_mods, exp_name in cases:
    b = hk.parse(s)
    assert b is not None, s
    mods, base = b
    assert set(mods) == set(exp_mods), (s, mods)
    assert hk.base_name(b) == exp_name, (s, hk.base_name(b))
    print("   %-18s -> %s" % (s, hk.base_name(b)))
assert hk.describe(hk.parse("ctrl+f8")) == "CTRL+F8"
assert hk.describe(hk.parse("a")) == "A"
assert hk.describe(None) == "未设置"
print("   展示: %s / %s" % (hk.describe(hk.parse("ctrl+f8")),
                            hk.describe(hk.parse("a"))))

print("=== 2) 非法 / 修饰键本身 ===")
for s in ("", None, "foo+bar", "ctrl", "shift", "alt"):
    assert hk.parse(s) is None, s
print("   全部正确拒绝")

print("=== 3) mod_name ===")
assert hk.mod_name(keyboard.Key.ctrl_l) == "ctrl"
assert hk.mod_name(keyboard.Key.shift) == "shift"
assert hk.mod_name(keyboard.Key.f8) is None
assert hk.mod_name(keyboard.KeyCode.from_char("a")) is None
print("   OK")

print("=== 4) 默认配置读写往返 ===")
p = os.path.join(tempfile.gettempdir(), "_mh_hotkeys.json")
bindings = hk.load_bindings(p)          # 文件不存在 -> 默认
assert bindings["record_toggle"][1] == keyboard.Key.f8
assert bindings["play_toggle"][1] == keyboard.Key.f9
assert bindings["stop_all"] is None
hk.save(p, bindings)
bindings2 = hk.load_bindings(p)
assert bindings2 == bindings, (bindings, bindings2)
os.remove(p)
print("   默认 F8/F9 正确，保存/读取一致")

print("=== 5) key_name 匹配（按下时的 vk 形态与配置的 char 形态一致） ===")
pressed_a = keyboard.KeyCode(vk=65, char="a")   # 实际按下的 'a'
cfg_a = keyboard.KeyCode.from_char("a")         # 配置解析出的 'a'
assert hk.key_name(pressed_a) == hk.key_name(cfg_a) == "a"
assert hk.key_name(keyboard.Key.f8) == "f8"
assert hk.key_name(keyboard.KeyCode.from_vk(1)) == "1"
assert hk.parse("1") is not None
assert hk.base_name(hk.parse("1")) == "1"
print("   OK")

print("\nALL TESTS PASSED")
