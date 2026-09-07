# -*- coding: utf-8 -*-
"""回放模块：按事件顺序注入鼠标 / 键盘，支持延时、加速、循环、坐标缩放和取消。"""
import threading
import time

from pynput import keyboard, mouse

BUTTON_MAP = {
    "left": mouse.Button.left,
    "right": mouse.Button.right,
    "middle": mouse.Button.middle,
}


class Player:
    def __init__(self):
        self._mouse = mouse.Controller()
        self._keyboard = keyboard.Controller()
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._held_keys = []
        # 最近注入的按键名 -> 注入时刻(perf_counter)。用于让全局热键监听
        # 忽略本软件自己回放注入的按键，避免"回放中途自触发热键打断自己"。
        self._injected = {}
        self._inject_lock = threading.Lock()

    def cancel(self):
        self._cancel.set()

    def is_cancelled(self):
        return self._cancel.is_set()

    def recently_injected(self, key_name, window=0.3):
        """key_name 是否在最近 window 秒内被本播放器注入过。

        回放注入的按键会被全局钩子再次收到，若不区分，回放里只要含有与热键
        相同的键（如 f9），就会误触发"停止/播放"而中断自己。此方法供主界面
        在触发热键动作前判断该按键是否来自回放注入。
        """
        if not key_name:
            return False
        with self._inject_lock:
            t = self._injected.get(key_name)
        return t is not None and (time.perf_counter() - t) <= window

    def play(self, data, speed=1.0, loops=1, scale_to=None, pre_delay=0.0,
             on_stage=None):
        """按顺序回放 events。

        speed     : 速度倍率（1.0 = 原速），延时 = 记录延时 / speed
        loops     : 循环次数
        scale_to  : 坐标缩放 (sx, sy)，把录制坐标映射到当前屏幕
        pre_delay : 回放前的倒计时秒数（用于切换到目标窗口）
        on_stage  : 阶段回调，如显示"倒计时/第几遍"
        """
        self._cancel.clear()
        self._held_keys = []
        events = data.get("events", [])

        def stage(msg):
            if on_stage:
                on_stage(msg)

        try:
            if pre_delay > 0:
                self._countdown(pre_delay, stage)
            if self._cancel.is_set():
                return
            for loop_idx in range(1, loops + 1):
                if self._cancel.is_set():
                    break
                stage("第 %d/%d 遍开始" % (loop_idx, loops))
                for ev in events:
                    if self._cancel.is_set():
                        return
                    # 延时 = 记录延时 / 速度，毫秒并取整（整数延时，避免浮点抖动）
                    self._wait(round(ev.get("delay_ms", 0) / max(speed, 0.01)))
                    # 单个事件注入失败只跳过该事件并继续，绝不让它中断整个回放
                    try:
                        self._dispatch(ev, scale_to)
                    except Exception as e:
                        stage("跳过异常事件 [%s]: %s" % (ev.get("type"), e))
        finally:
            self._release_held()

    # ---------- 内部 ----------
    def _countdown(self, seconds, stage):
        end = time.perf_counter() + seconds
        while True:
            if self._cancel.is_set():
                return
            now = time.perf_counter()
            remain = end - now
            if remain <= 0:
                break
            if int(remain) >= 1:
                stage("倒计时 %d 秒..." % (int(remain) + 1))
            time.sleep(min(0.25, remain))

    def _wait(self, ms):
        """等待 ms 毫秒，期间可被取消（每 5ms 检查一次）。"""
        if ms <= 0:
            return
        end = time.perf_counter() + ms / 1000.0
        while True:
            if self._cancel.is_set():
                return
            now = time.perf_counter()
            if now >= end:
                break
            time.sleep(min(0.005, end - now))

    def _dispatch(self, ev, scale_to):
        typ = ev.get("type")
        if typ == "mouse_move":
            x, y = ev.get("x", 0), ev.get("y", 0)
            if scale_to:
                x = round(x * scale_to[0])
                y = round(y * scale_to[1])
            self._mouse.position = (x, y)
            return
        if typ in ("mouse_down", "mouse_up", "wheel"):
            x, y = ev.get("x", 0), ev.get("y", 0)
            if scale_to:
                x = round(x * scale_to[0])
                y = round(y * scale_to[1])
            if typ == "wheel":
                self._mouse.position = (x, y)
                self._mouse.scroll(0, ev.get("dy", 0))
                return
            btn = BUTTON_MAP.get(ev.get("button"))
            if btn is None:
                return
            self._mouse.position = (x, y)
            if typ == "mouse_down":
                self._mouse.press(btn)
            else:
                self._mouse.release(btn)
        elif typ in ("key_down", "key_up"):
            key = self._to_pynput_key(ev)
            if key is None:
                return
            name = self._key_name(key)
            if name:
                with self._inject_lock:
                    self._injected[name] = time.perf_counter()
            with self._lock:
                if typ == "key_down":
                    self._keyboard.press(key)
                    self._held_keys.append(key)
                else:
                    self._keyboard.release(key)
                    if key in self._held_keys:
                        self._held_keys.remove(key)

    @staticmethod
    def _to_pynput_key(ev):
        """把事件字典里的 key 描述还原成 pynput 的 key 对象。

        vk 是调整界面中明确可编辑的执行参数，因此有有效 vk 时优先使用它；
        key 作为可读名称和没有 vk 时的回退。这样只修改 vk 也会真正生效。
        """
        vk = ev.get("vk")
        if vk is not None:
            try:
                return keyboard.KeyCode.from_vk(int(vk))
            except (TypeError, ValueError):
                pass
        name = ev.get("key")
        if name:
            key = getattr(keyboard.Key, name, None)
            if key is not None:
                return key
        char = ev.get("char")
        if char:
            return keyboard.KeyCode.from_char(char)
        return None

    @staticmethod
    def _key_name(key):
        """pynput key 对象 -> 可比较的按键名（与 hotkeys.key_name 口径一致）。"""
        if isinstance(key, keyboard.Key):
            return key.name
        if isinstance(key, keyboard.KeyCode):
            return key.char if key.char else str(key.vk)
        return None

    def _release_held(self):
        """回放结束后释放所有仍按住的键，避免“卡键”。"""
        with self._lock:
            for key in reversed(self._held_keys):
                try:
                    self._keyboard.release(key)
                except Exception:
                    pass
            self._held_keys = []
