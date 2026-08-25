# -*- coding: utf-8 -*-
"""录制模块：通过全局钩子捕获鼠标点击 / 键盘按键，并记录相对延时。"""
import ctypes
import time

from pynput import keyboard, mouse

user32 = ctypes.windll.user32


def enable_dpi_awareness():
    """让进程按物理像素工作。

    若显示器开了 DPI 缩放（如 125%），pynput 的“移动事件”返回逻辑像素、
    “点击事件”返回物理像素，两者混用会导致回放时点击位置整体偏移。
    在进程最早阶段开启 DPI 感知后，所有坐标统一为物理像素，即修复此问题。
    """
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)   # PER_MONITOR_DPI_AWARE
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


enable_dpi_awareness()

MOUSE_BUTTON_ALIAS = {
    mouse.Button.left: "left",
    mouse.Button.right: "right",
    mouse.Button.middle: "middle",
}


def screen_size():
    """返回主显示器分辨率 (宽, 高)。"""
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def _vk_of(key):
    try:
        return getattr(key.value, "vk", None)
    except Exception:
        return None


def _normalize_keycode_name(char, vk):
    """把 KeyCode 还原成可读按键名。

    按住 Ctrl 时 Windows/pynput 会把字母变成控制字符（如 Ctrl+C -> \\x03、
    Ctrl+V -> \\x16），这里还原为 c / v，便于显示与编辑。
    """
    if char and len(char) == 1:
        code = ord(char)
        if code < 32:
            if vk is not None and 0x41 <= vk <= 0x5A:
                return chr(vk).lower()
            if 1 <= code <= 26:  # Ctrl+A .. Ctrl+Z
                return chr(code + 64).lower()
        else:
            return char
    if vk is not None:
        if 0x41 <= vk <= 0x5A:
            return chr(vk).lower()
        if 0x30 <= vk <= 0x39:
            return chr(vk)
        return str(vk)
    return char


def key_desc(key):
    """把 pynput 的 key 对象转成可序列化字典（完整英文名，附带 vk 虚拟键码）。"""
    if isinstance(key, keyboard.Key):
        return {"key": key.name, "vk": _vk_of(key)}
    if isinstance(key, keyboard.KeyCode):
        name = _normalize_keycode_name(key.char, key.vk)
        d = {"key": name, "vk": key.vk}
        if name and len(name) == 1 and name.isprintable():
            d["char"] = name
        return d
    return {"key": str(key), "vk": None}


class Recorder:
    def __init__(self, excluded_window_getter=None, our_hwnd_getter=None,
                 excluded_keys=(), move_interval_ms=0):
        self.events = []          # 录制的事件列表
        self.recording = False
        self.screen_w = 0
        self.screen_h = 0
        self._excluded_window_getter = excluded_window_getter  # () -> (x,y,w,h)
        self._our_hwnd_getter = our_hwnd_getter                # () -> int|None
        self._excluded_keys = set(excluded_keys)               # 不录制的按键(热键)
        self._move_interval_ms = int(move_interval_ms) or 0    # 0 = 不记录移动
        self._last_move_t = 0.0
        self._t0 = 0.0
        self._last_t = 0.0
        self._down = set()         # 当前按住的键，用于过滤长按自动重复
        self._mouse_listener = None
        self._key_listener = None
        self._filter_stats = {}    # 每种"被过滤掉的事件"计数，用于诊断 0 事件

    # ---------- 控制 ----------
    def start(self):
        self.events = []
        self._down = set()
        self._filter_stats = {"in_window": 0, "focused": 0,
                              "excluded_key": 0, "auto_repeat": 0}
        self.screen_w, self.screen_h = screen_size()
        self._t0 = time.perf_counter()
        self._last_t = self._t0
        self._last_move_t = 0.0
        self.recording = True
        self._mouse_listener = mouse.Listener(on_move=self._on_move,
                                              on_click=self._on_click,
                                              on_scroll=self._on_scroll)
        self._key_listener = keyboard.Listener(on_press=self._on_press,
                                               on_release=self._on_release)
        self._mouse_listener.start()
        self._key_listener.start()

    def stop(self):
        self.recording = False
        for ln in (self._mouse_listener, self._key_listener):
            if ln is not None:
                try:
                    ln.stop()
                except Exception:
                    pass
        self._mouse_listener = None
        self._key_listener = None

    def elapsed_seconds(self):
        return time.perf_counter() - self._t0

    def listeners_alive(self):
        """返回 (鼠标监听器, 键盘监听器) 是否都处于运行状态。"""
        def alive(ln):
            try:
                return bool(ln and ln.is_alive())
            except Exception:
                return False
        return alive(self._mouse_listener), alive(self._key_listener)

    def filter_stats_text(self):
        """把过滤计数整理成可读文本，用于定位"0 事件"类问题。"""
        s = self._filter_stats
        parts = []
        if s.get("in_window"):
            parts.append("在宏窗口内的鼠标事件 %d 次" % s["in_window"])
        if s.get("focused"):
            parts.append("宏窗口在前台时按键 %d 次" % s["focused"])
        if s.get("excluded_key"):
            parts.append("热键 %d 次" % s["excluded_key"])
        if s.get("auto_repeat"):
            parts.append("长按自动重复 %d 次" % s["auto_repeat"])
        return "；".join(parts) if parts else "无过滤"

    def set_excluded_keys(self, keys):
        """更新“不录制”的按键集合（快捷键被修改时调用）。"""
        self._excluded_keys = set(keys)

    def set_move_interval_ms(self, ms):
        """设置鼠标移动采样间隔（毫秒），0 表示不记录鼠标移动轨迹。"""
        self._move_interval_ms = int(ms) if ms else 0

    # ---------- 内部 ----------
    def _push(self, ev):
        now = time.perf_counter()
        ev["delay_ms"] = int(round((now - self._last_t) * 1000))
        self._last_t = now
        self.events.append(ev)

    def _in_our_window(self, x, y):
        if not self._excluded_window_getter:
            return False
        try:
            rect = self._excluded_window_getter()
        except Exception:
            return False
        if not rect:
            return False
        rx, ry, rw, rh = rect
        return rx <= x <= rx + rw and ry <= y <= ry + rh

    def _our_window_focused(self):
        if not self._our_hwnd_getter:
            return False
        try:
            hwnd = self._our_hwnd_getter()
        except Exception:
            return False
        if not hwnd:
            return False
        return user32.GetForegroundWindow() == hwnd

    def _is_excluded_key(self, key):
        return key in self._excluded_keys

    # ---------- 回调（钩子线程中执行） ----------
    def _on_move(self, x, y):
        if not self.recording or self._move_interval_ms <= 0:
            return
        if self._in_our_window(x, y):
            self._filter_stats["in_window"] += 1
            return
        now = time.perf_counter()
        if now - self._last_move_t < self._move_interval_ms / 1000.0:
            return
        self._last_move_t = now
        self._push({"type": "mouse_move", "x": int(x), "y": int(y)})

    def _on_click(self, x, y, button, pressed):
        if not self.recording:
            return
        if self._in_our_window(x, y):
            self._filter_stats["in_window"] += 1
            return
        b = MOUSE_BUTTON_ALIAS.get(button)
        if b is None:
            return
        self._push({"type": "mouse_down" if pressed else "mouse_up",
                    "button": b, "x": int(x), "y": int(y)})

    def _on_scroll(self, x, y, dx, dy):
        if not self.recording:
            return
        if self._in_our_window(x, y):
            self._filter_stats["in_window"] += 1
            return
        self._push({"type": "wheel", "x": int(x), "y": int(y), "dy": int(dy)})

    def _on_press(self, key):
        if not self.recording:
            return
        if self._is_excluded_key(key):
            self._filter_stats["excluded_key"] += 1
            return
        if self._our_window_focused():
            self._filter_stats["focused"] += 1
            return
        if key in self._down:      # 长按自动重复，跳过
            self._filter_stats["auto_repeat"] += 1
            return
        self._down.add(key)
        self._push({"type": "key_down", **key_desc(key)})

    def _on_release(self, key):
        if not self.recording:
            return
        if self._is_excluded_key(key):
            self._filter_stats["excluded_key"] += 1
            return
        if self._our_window_focused():
            self._filter_stats["focused"] += 1
            return
        self._down.discard(key)
        self._push({"type": "key_up", **key_desc(key)})
