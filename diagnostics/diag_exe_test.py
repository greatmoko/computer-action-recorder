# -*- coding: utf-8 -*-
"""端到端诊断：启动真实 exe，注入 F8 开始录制 -> 窗口外鼠标点击 -> F8 停止，
检查 recordings 目录是否生成 .mhrec 文件以及其中包含的事件数。
"""
import ctypes
import ctypes.wintypes
import os
import subprocess
import sys
import time

import pynput.keyboard
import pynput.mouse

user32 = ctypes.windll.user32
PROJ = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
EXE = os.path.join(PROJ, "dist", "MacroRecorder.exe")
REC_DIR = os.path.join(PROJ, "dist", "recordings")
TITLE = "MyHome 鼠标键盘宏录制器"

# 清理旧录制文件，便于判定新文件
os.makedirs(REC_DIR, exist_ok=True)
for f in os.listdir(REC_DIR):
    if f.endswith(".mhrec"):
        os.remove(os.path.join(REC_DIR, f))

# 0) 杀掉可能残留的实例
subprocess.run(["taskkill", "/IM", "MacroRecorder.exe", "/F"],
               capture_output=True)
time.sleep(1)

# 1) 启动 exe
proc = subprocess.Popen([EXE])
print("[1] 已启动 exe，等待初始化...")
time.sleep(4)

hwnd = user32.FindWindowW(None, TITLE)
if not hwnd:
    print("[!] 未找到主窗口（FindWindowW 返回 0）")
    proc.terminate()
    sys.exit(1)
rect = ctypes.wintypes.RECT()
user32.GetWindowRect(hwnd, ctypes.byref(rect))
print("[2] 主窗口句柄=%s 区域=(%d,%d)-(%d,%d)"
      % (hwnd, rect.left, rect.top, rect.right, rect.bottom))

# 2) 计算窗口外的点击点（依次尝试 下方/右侧/左侧/上方）
sw, sh = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
points = [
    (max(rect.left + 10, 0), min(rect.bottom + 40, sh - 20)),   # 下方
    (min(rect.right + 40, sw - 20), max(rect.top + 10, 0)),     # 右侧
    (max(rect.left - 40, 20), max(rect.top + 10, 0)),           # 左侧
    (max(rect.left + 10, 0), max(rect.top - 40, 20)),           # 上方
]
px, py = points[0]
for (cx, cy) in points:
    if 0 <= cx < sw and 0 <= cy < sh:
        px, py = cx, cy
        break
print("[3] 注入点击点=(%d, %d)  屏幕=%dx%d" % (px, py, sw, sh))

kb = pynput.keyboard.Controller()
ms = pynput.mouse.Controller()

def tap_f8():
    kb.press(pynput.keyboard.Key.f8)
    time.sleep(0.06)
    kb.release(pynput.keyboard.Key.f8)
    time.sleep(0.4)

# 3) F8 开始录制
tap_f8()
print("[4] 已注入 F8 开始录制，操作 2 秒...")
time.sleep(0.5)

# 3.5) 注入窗口内点击（应被"窗口内过滤"排除，不会出现在文件里）
ix = max(rect.left + 100, 0)
iy = max(rect.top + 100, 0)
ms.position = (ix, iy)
time.sleep(0.1)
ms.press(pynput.mouse.Button.left)
time.sleep(0.08)
ms.release(pynput.mouse.Button.left)
print("[4.5] 已注入窗口内点击 (%d,%d)（预期被过滤）" % (ix, iy))
time.sleep(0.3)

# 4) 注入窗口外鼠标点击（按下+松开）
ms.position = (px, py)
time.sleep(0.1)
ms.press(pynput.mouse.Button.left)
time.sleep(0.08)
ms.release(pynput.mouse.Button.left)
time.sleep(0.4)
print("[5] 已注入窗口外鼠标左键点击")

# 也注入一个按键 F13（若窗口聚焦会被过滤，属预期）
kb.press(pynput.keyboard.Key.f13)
time.sleep(0.06)
kb.release(pynput.keyboard.Key.f13)
print("[6] 已注入 F13")

time.sleep(0.5)
# 5) F8 停止录制
tap_f8()
print("[7] 已注入 F8 停止录制")
time.sleep(1.0)

# 6) 检查生成的文件
found = []
for f in os.listdir(REC_DIR):
    if f.endswith(".mhrec"):
        found.append(f)
if not found:
    print("[结果] FAIL: recordings 目录没有任何 .mhrec 文件生成！")
else:
    path = os.path.join(REC_DIR, found[0])
    data = open(path, "rb").read()
    print("[结果] OK: 生成了 %s (%d 字节)" % (found[0], len(data)))
    import json
    try:
        obj = json.loads(data)
        evs = obj.get("events", [])
        print("  事件数=%d  screen=%sx%s" % (
            len(evs), obj.get("screen_w"), obj.get("screen_h")))
        for e in evs:
            print("   ", e)
        has_inside = any(e.get("type") in ("mouse_down", "mouse_up")
                         and abs(e.get("x", 0) - ix) < 120
                         and abs(e.get("y", 0) - iy) < 120
                         for e in evs)
        print("  窗口内点击是否被错误录制: %s（应为 False）" % has_inside)
    except Exception as ex:
        print("  无法解析录制文件: %s" % ex)

# 7) 关闭 exe
try:
    user32.PostMessageW(hwnd, 0x0010, 0, 0)   # WM_CLOSE
    time.sleep(1.5)
except Exception:
    pass
proc.terminate()
print("[8] 已关闭 exe")
