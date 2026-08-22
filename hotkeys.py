# -*- coding: utf-8 -*-
"""全局快捷键：动作与按键的映射、配置读写、字符串 <-> pynput key 互转。

配置保存到 app 同目录 hotkeys.json。支持 Ctrl / Alt / Shift / Win 组合，
存储格式为 "f8"、"ctrl+f8" 这样的字符串，None 表示未绑定。
"""
import json

from pynput import keyboard as _kb

# 可配置的动作 -> 中文说明
ACTIONS = {
    "record_toggle": "开始 / 停止录制",
    "play_toggle":   "播放选中项 / 停止回放",
    "stop_all":      "紧急停止（停止录制或回放）",
}

# 每个动作的默认快捷键（None = 不绑定）
DEFAULT_HOTKEYS = {
    "record_toggle": "f8",
    "play_toggle":   "f9",
    "stop_all":      None,
}

# 修饰键 -> 规范名（统一左右键）
_MOD_ALIAS = {
    "ctrl": "ctrl", "ctrl_l": "ctrl", "ctrl_r": "ctrl",
    "alt": "alt", "alt_l": "alt", "alt_r": "alt", "alt_gr": "alt",
    "shift": "shift", "shift_l": "shift", "shift_r": "shift",
    "cmd": "cmd", "cmd_l": "cmd", "cmd_r": "cmd",
}

_MOD_DISPLAY = {"ctrl": "Ctrl", "alt": "Alt", "shift": "Shift", "cmd": "Win"}
_MOD_ORDER = ("ctrl", "alt", "shift", "cmd")


def mod_name(key):
    """返回该按键的规范修饰名；若不是修饰键返回 None。"""
    if isinstance(key, _kb.Key):
        return _MOD_ALIAS.get(key.name)
    return None


def _base_key(name):
    """'f8' / 'enter' / 'a' / '65' -> pynput key 对象；无法识别返回 None。"""
    if not name:
        return None
    k = getattr(_kb.Key, name, None)
    if k is not None:
        return k
    if len(name) == 1:
        return _kb.KeyCode.from_char(name)
    if name.isdigit():
        return _kb.KeyCode.from_vk(int(name))
    return None


def parse(s):
    """'ctrl+f8' -> (frozenset({'ctrl'}), Key.f8)；非法或未绑定返回 None。"""
    if not s:
        return None
    parts = [p.strip().lower() for p in str(s).split("+") if p.strip()]
    if not parts:
        return None
    mods = set()
    for m in parts[:-1]:
        if m not in _MOD_ALIAS:
            return None
        mods.add(_MOD_ALIAS[m])
    base = _base_key(parts[-1])
    if base is None:
        return None
    if isinstance(base, _kb.Key) and base.name in _MOD_ALIAS:
        return None   # 不能把修饰键本身当快捷键
    return (frozenset(mods), base)


def key_name(key):
    """pynput key 对象 -> 存储用字符串（如 'f8'、'a'、'65'）。"""
    if isinstance(key, _kb.Key):
        return key.name
    if isinstance(key, _kb.KeyCode):
        return key.char if key.char else str(key.vk)
    return None


def base_name(binding):
    """binding -> 'ctrl+f8'；未绑定返回 None。"""
    if binding is None:
        return None
    mods, base = binding
    name = key_name(base)
    if name is None:
        return None
    parts = [m for m in _MOD_ORDER if m in mods]
    return "+".join(parts + [name])


def describe(binding):
    """binding -> 展示用字符串（如 'Ctrl+F8'、'F9'）；未绑定返回 '未设置'。"""
    if binding is None:
        return "未设置"
    name = base_name(binding)
    if name is None:
        return "未设置"
    return "+".join(p.upper() for p in name.split("+"))


def load(path):
    """读取配置文件，未找到或损坏时返回默认配置（原始字符串）。"""
    cfg = dict(DEFAULT_HOTKEYS)
    try:
        with open(path, "r", encoding="utf-8") as f:
            saved = json.load(f)
        for k in ACTIONS:
            if k in saved:
                cfg[k] = saved[k]
    except Exception:
        pass
    return cfg


def load_bindings(path):
    """读取并解析配置，返回 {动作: binding}；无效条目回退到默认。"""
    cfg = load(path)
    out = {}
    for a in ACTIONS:
        b = parse(cfg.get(a))
        if b is None:
            b = parse(DEFAULT_HOTKEYS[a])
        out[a] = b
    return out


def save(path, bindings):
    """保存 {动作: binding} 到配置文件。"""
    with open(path, "w", encoding="utf-8") as f:
        json.dump({a: base_name(b) for a, b in bindings.items()},
                  f, ensure_ascii=False, indent=1)
