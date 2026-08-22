# -*- coding: utf-8 -*-
"""录制文件的保存与加载。

文件为 JSON 文本（扩展名 .mhrec），可直接用文本编辑器查看/修改。
事件字段（v2，全部为可读的完整英文名）：
    delay_ms : 距上一个事件的延时（毫秒）
    type     : mouse_down 鼠标按下 / mouse_up 鼠标松开 / wheel 滚轮
               / key_down 按键按下 / key_up 按键松开
    button   : 鼠标按钮 left 左键 / right 右键 / middle 中键
    x, y     : 鼠标坐标（像素）
    dy       : 滚轮滚动量
    key      : 按键名称，如 f8 / enter / shift / a
    vk       : 键盘虚拟键码
    char     : 字符（备用）

v1 的老文件（使用 k/b 等缩写）会在加载时自动转换为 v2。
"""
import json
import time

FORMAT_VERSION = 2
FILE_EXT = ".mhrec"

# 老格式(v1)缩写 -> 新格式(v2)完整名称
_SHORT_TO_TYPE = {
    "md": "mouse_down", "mu": "mouse_up", "mw": "wheel",
    "kd": "key_down", "ku": "key_up",
}
_SHORT_TO_BUTTON = {"l": "left", "r": "right", "m": "middle"}

README_TEXT = (
    "type: mouse_down按下/mouse_up松开/wheel滚轮/mouse_move移动/"
    "key_down按键按下/key_up按键松开；"
    "button: left左键/right右键/middle中键；"
    "delay_ms: 距上一个事件的毫秒数；x,y: 鼠标坐标；dy: 滚轮滚动量；"
    "key: 按键名称(如f8/enter/a)；vk: 键盘虚拟键码；char: 字符"
)


def build(data_events, screen_w, screen_h):
    return {
        "app": "MyHome Macro Recorder",
        "format": FORMAT_VERSION,
        "recorded_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "screen_w": int(screen_w),
        "screen_h": int(screen_h),
        "说明": README_TEXT,
        "events": list(data_events),
    }


def save(data, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


def _normalize_old_event(ev):
    """把 v1 缩写事件转换成 v2 完整名称事件。"""
    n = {}
    if "d" in ev:
        n["delay_ms"] = ev["d"]
    k = ev.get("k")
    if k:
        n["type"] = _SHORT_TO_TYPE.get(k, k)
    if "b" in ev:
        n["button"] = _SHORT_TO_BUTTON.get(ev["b"], ev["b"])
    for field in ("x", "y", "dy", "vk", "char"):
        if field in ev:
            n[field] = ev[field]
    if "name" in ev:
        n["key"] = ev["name"]
    elif "char" in ev and ev["char"]:
        n["key"] = ev["char"]
    return n


def load(path):
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    ver = data.get("format", 1)
    if ver > FORMAT_VERSION:
        raise ValueError("文件格式版本过高（%d > %d），请升级软件后打开" % (ver, FORMAT_VERSION))
    events = data.get("events")
    if not isinstance(events, list):
        raise ValueError("文件内容不正确（缺少 events 列表）")
    if ver < 2:
        data["events"] = [_normalize_old_event(ev) for ev in events]
        data["format"] = FORMAT_VERSION
    return data
